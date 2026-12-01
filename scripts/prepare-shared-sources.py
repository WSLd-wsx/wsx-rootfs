#!/usr/bin/env python3
"""Prepare source-only shared assets from existing private components; never compile."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

import component_registry as registry
from operations_provenance import repositories
from component_materials import sha
from shared_sources import ROOT, REPOSITORY, INDEX, make_bundle, verify_bundle, download_index


def gh(*args):
    return subprocess.check_output(['gh', *map(str,args)], text=True)


def api(path):
    if path.startswith(tuple(f'repos/{name}/' for name in repositories())):
        token = os.environ.get('WSX_OPS_TOKEN')
        if not token:
            raise ValueError('Operations run access requires WSX_OPS_TOKEN')
        return json.loads(subprocess.check_output(['gh', 'api', path], text=True,
                                                  env=dict(os.environ, GH_TOKEN=token)))
    return json.loads(gh('api',path))


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace('-','_'), ROOT/'scripts'/name)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def releases():
    pages = json.loads(gh('api', '--paginate', '--slurp', f'repos/{REPOSITORY}/releases?per_page=100'))
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise ValueError('Invalid release listing')
    return [release for page in pages for release in page]


def find_release(tag, attempts=10):
    # GitHub's tag endpoint does not resolve unpublished Drafts reliably.
    # Discover the authenticated Draft through the list, then use its stable ID.
    for attempt in range(attempts):
        matches=[r for r in releases() if r['tag_name']==tag]
        if len(matches)>1:
            raise ValueError('Duplicate shared source release')
        if matches:
            return api(f'repos/{REPOSITORY}/releases/{matches[0]["id"]}')
        if attempt+1<attempts:
            time.sleep(2)
    raise ValueError('Shared source Draft not visible yet; retry with the same inputs')


def acquire(profile, directory, pin=None, *, reference=None):
    if pin is None and reference is None:
        config = json.loads((ROOT/'components/source-delivery.json').read_text())
        pin = config['component_origins'][profile]
    if reference is None:
        if not isinstance(pin, dict):
            raise ValueError('A verified component origin is required')
        run_repo = pin.get('run_repository', REPOSITORY)
        if run_repo not in (REPOSITORY, *repositories()):
            raise ValueError('Unapproved component workflow repository')
        run = api(f'repos/{run_repo}/actions/runs/{pin["run_id"]}')
        load_script('reuse-components.py').validate_origin(pin,profile,REPOSITORY,run,{})
        reference = pin['image']
    else:
        registry.require_private()
    package = directory/'package'; package.mkdir()
    with registry.docker_session() as env:
        origin = registry.fetch(reference,package,pin,profile,env)
    manifest_sha = sha(package/'manifest.json')
    if pin is not None and manifest_sha != pin['manifest_sha256']:
        raise ValueError('Original component manifest differs from approved pin')
    if pin is None:
        (directory/'component-pin.json').write_text(json.dumps(dict(origin, manifest_sha256=manifest_sha)))
    manifest = json.loads((package/'manifest.json').read_text())
    admitted = directory/'admitted'
    load_script('consume-source-components.py').consume(package,admitted,profile,manifest['sha256'])
    return admitted


def publish_draft(bundle):
    index = verify_bundle(bundle)
    if any('recipe_member' in r for r in index['files']):
        raise ValueError('Ubuntu inline source evidence is published with the rootfs')
    names = [r['name'] for r in index['files']] + [INDEX]
    return publish_assets(bundle, index['tag'], names, 'Shared graphics sources: '+index['profile'])


def publish_assets(bundle, tag, names, title, *, reuse_published=False):
    matches = [r for r in releases() if r['tag_name']==tag]
    if len(matches)>1:
        raise ValueError('Duplicate shared source release')
    if not matches:
        notes = ('Shared graphics source materials only; contains no rootfs or graphics binaries.\n\n'
                 'Notices, fixed origins and changes are separate from retained upstream source archives.\n'
                 'The original private component package is unchanged.\n'
                 'Do not use a Draft URL as public source delivery; publication and pin activation are separate.\n')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'notes.txt';path.write_text(notes)
            gh('release','create',tag,'--repo',REPOSITORY,'--draft','--target',subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
               '--title',title,'--notes-file',path)
    release = find_release(tag)
    assets = {a['name']:a for a in release['assets']}
    if len(assets) != len(release['assets']):
        raise ValueError('Duplicate shared source release assets')
    if set(assets)-set(names):
        raise ValueError('Unexpected shared source release assets')
    # Preflight all existing assets before uploading; never overwrite public bytes.
    for name,asset in assets.items():
        expected=sha(bundle/name)
        if asset['size']!=(bundle/name).stat().st_size or asset.get('digest')!='sha256:'+expected:
            raise ValueError('Existing shared source asset differs: '+name)
    if not release['draft'] and set(assets)!=set(names):
        raise ValueError('Incomplete public shared source release; do not mutate')
    if reuse_published and not release['draft']:
        return release
    for name in names:
        if name not in assets:
            gh('release','upload',tag,bundle/name,'--repo',REPOSITORY)
    release=api(f'repos/{REPOSITORY}/releases/{release["id"]}')
    assets={a['name']:a for a in release['assets']}
    if len(assets)!=len(release['assets']) or set(assets)!=set(names):
        raise ValueError('Incomplete shared source upload')
    # Read back every source-only asset, without changing release visibility.
    with tempfile.TemporaryDirectory() as temporary:
        for name in names:
            path=Path(temporary)/name
            with path.open('wb') as stream:
                subprocess.run(['gh','api','-H','Accept: application/octet-stream',
                    f'repos/{REPOSITORY}/releases/assets/{assets[name]["id"]}'],stdout=stream,check=True)
            if sha(path)!=sha(bundle/name):
                raise ValueError('Shared source read-back mismatch: '+name)
    if INDEX not in names:
        return release
    return dict(tag=tag,manifest_sha256=sha(bundle/INDEX),draft=release['draft'],
                release_id=release['id'],url=release['html_url'])


def publish_public(bundle):
    """Publish a fully read-back source-only Draft and verify anonymous access."""
    index = verify_bundle(bundle)
    repo = api('repos/' + REPOSITORY)
    if repo.get('full_name') != REPOSITORY or repo.get('private') is not False:
        raise ValueError('Public source publication requires the approved public repository')
    for row in index['files']:
        if 'release_tag' in row:
            upstream = publish_assets(bundle, row['release_tag'], [row['name']],
                                      'Shared upstream graphics archives: Ubuntu GNOME',
                                      reuse_published=True)
            if upstream['draft']:
                gh('release', 'edit', row['release_tag'], '--repo', REPOSITORY,
                   '--draft=false', '--prerelease', '--latest=false')
    if any('recipe_member' in row for row in index['files']):
        return dict(tag=index['tag'], manifest_sha256=sha(bundle/INDEX))
    result = publish_draft(bundle)
    if result['tag'] != index['tag'] or result['manifest_sha256'] != sha(bundle/INDEX):
        raise ValueError('Published source identity differs from verified bundle')
    if result['draft']:
        gh('release', 'edit', result['tag'], '--repo', REPOSITORY,
           '--draft=false', '--prerelease', '--latest=false')
    pin = dict(tag=result['tag'], manifest_sha256=result['manifest_sha256'])
    if download_index(pin, index['profile']) != (bundle/INDEX).read_bytes():
        raise ValueError('Public source index differs from verified bundle')
    return pin


def publish_private(bundle):
    """Publish source-only materials to the approved private repository."""
    index = verify_bundle(bundle)
    repo = api('repos/' + REPOSITORY)
    if repo.get('full_name') != REPOSITORY or repo.get('private') is not True:
        raise ValueError('Private source publication requires the approved private repository')
    result = publish_draft(bundle)
    if result['tag'] != index['tag'] or result['manifest_sha256'] != sha(bundle/INDEX):
        raise ValueError('Published source identity differs from verified bundle')
    if result['draft']:
        gh('release', 'edit', result['tag'], '--repo', REPOSITORY,
           '--draft=false', '--prerelease', '--latest=false')
    pin = dict(tag=result['tag'], manifest_sha256=result['manifest_sha256'])
    import os
    previous = os.environ.get('WSX_PRIVATE_SOURCE')
    os.environ['WSX_PRIVATE_SOURCE'] = '1'
    try:
        if download_index(pin, index['profile']) != (bundle/INDEX).read_bytes():
            raise ValueError('Private source index differs from verified bundle')
    finally:
        if previous is None:
            os.environ.pop('WSX_PRIVATE_SOURCE', None)
        else:
            os.environ['WSX_PRIVATE_SOURCE'] = previous
    return pin


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=('omarchy','cachyos-plasma'),required=True)
    parser.add_argument('--work',type=Path,required=True)
    component=parser.add_mutually_exclusive_group()
    component.add_argument('--component-digest', help='Published graphics package SHA-256 digest')
    component.add_argument('--component-pin',type=Path,
                        help='Explicit component origin JSON; all origin and package checks still apply')
    parser.add_argument('--require-current-compatibility',action='store_true',
                        help='Reject components whose compiled inputs differ from the current recipe')
    publication=parser.add_mutually_exclusive_group()
    publication.add_argument('--publish-draft',action='store_true')
    publication.add_argument('--publish-public',action='store_true',
                             help='Publish the verified source-only bundle as a public prerelease')
    publication.add_argument('--publish-private',action='store_true',
                             help='Publish the verified source-only bundle as a private prerelease')
    args=parser.parse_args()
    reference = None
    if args.component_digest is not None:
        if args.publish_draft or args.publish_public or args.publish_private:
            parser.error('--component-digest requires an existing published source release')
        reference = args.component_digest.strip().removeprefix(registry.IMAGE + '@')
        reference = registry.IMAGE + '@' + reference
        registry.check_reference(reference)
    args.work.mkdir(parents=True,exist_ok=False)
    pin=json.loads(args.component_pin.read_text()) if args.component_pin else None
    admitted=acquire(args.profile,args.work,pin,reference=reference)
    if args.require_current_compatibility:
        load_script('reuse-components.py').check_compatibility(ROOT,admitted)
    bundle=args.work/'shared-sources'
    index=make_bundle(admitted,bundle)
    result=dict(profile=args.profile,tag=index['tag'],manifest_sha256=sha(bundle/INDEX),
                original_size=(index['original_sources']['size'] if index.get('original_sources') else None),
                shared_files=[{k:f[k] for k in ('name','size','sha256')} for f in index['files']],
                index_size=(bundle/INDEX).stat().st_size,
                compiled=False,private_component_changed=False)
    (args.work/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    if reference:
        source = {key: result[key] for key in ('tag', 'manifest_sha256')}
        download_index(source, args.profile)
        result['public_source'] = source
    elif args.publish_draft:
        result['release']=publish_draft(bundle)
    elif args.publish_public:
        result['public_source']=publish_public(bundle)
    elif args.publish_private:
        result['public_source']=publish_private(bundle)
    (args.work/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    print('SHARED_SOURCE_RESULT '+json.dumps(result,separators=(',',':')))
