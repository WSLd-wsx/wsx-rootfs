# SPDX-License-Identifier: GPL-2.0-or-later
import importlib.util
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('promote_release', ROOT / 'scripts/promote-release.py')
promotion = importlib.util.module_from_spec(spec)
spec.loader.exec_module(promotion)


class PromotionTests(unittest.TestCase):
    tag = 'WSX-omarchy-4.5.0-r3'

    def test_run_suffix_is_removed_for_each_distribution(self):
        for tag in ('WSX-Omarchy-4.6', 'WSX-Omarchy-4.6.0', 'WSX-Ubuntu-26.04.1',
                    'WSX-Ubuntu-26.10', 'WSX-cachyos-plasma-2026.12', 'WSX-cachyos-plasma-2026.12.3'):
            with self.subTest(tag=tag):
                self.assertEqual(promotion.stable_tag(tag + '-47627074523'), tag)
                _, version = promotion.parse_install(tag)
                self.assertIsNotNone(version)
        self.assertEqual(promotion.stable_tag(self.tag), self.tag)

    def test_legacy_ubuntu_archive_retains_zstd_and_original_run(self):
        from test_contract import manifest
        current = manifest('26.04.1-r14', 'WSX-ubuntu')
        old = 'WSX-Ubuntu-26.04.1'
        run = '47480403466'
        current.update(image_version='26.04.1', upstream_image_sha256='f' * 64,
                       asset_name=old + '-x86_64.rootfs.tar.zst')
        records = {name: {'size': 1, 'sha256': 'e' * 64} for name in promotion.asset_names(current)}
        records.update(promotion.archive_assets(current))
        marker = {'schema_version': 1, 'build_identity': current['build_identity'], 'assets': records}
        source = {'source_commit': current['build_commit']}
        notes = f'[Build and offline audit](https://github.com/{promotion.REPO}/actions/runs/{run})'
        run_record = {'id': int(run), 'head_sha': current['build_commit'], 'conclusion': 'success'}
        with patch.object(promotion, 'api', return_value=run_record):
            self.assertEqual(promotion.source_run_id(source, {'build_inputs': {}}, notes), run)
        with patch.object(promotion, 'api', return_value=run_record | {'head_sha': '0' * 40}):
            with self.assertRaisesRegex(ValueError, 'differs from the release commit'):
                promotion.source_run_id(source, {}, notes)
        archived, files = promotion.retag_payload(current, marker, f'{old}-{run}')
        self.assertEqual(archived['asset_name'], f'{old}-{run}-x86_64.rootfs.tar.zst')
        self.assertEqual(archived['sha256'], current['sha256'])
        promotion.validate_completion(archived, json.loads(files['completion.json']))

    def test_cachyos_iso_promotes_in_place_with_audit_link(self):
        run = '48504069794'
        tag = f'WSX-CachyOS-261123-{run}'
        notes = promotion.stable_release_notes({
            'tag': tag, 'graphics_stack': 'arch-system', 'source_commit': 'c' * 40,
            'verified_asset_hashes': {'archive_sha256': 'b' * 64},
        })
        self.assertIn(f'.\\wsx.exe --install {tag}\n', notes)
        self.assertIn(f'https://github.com/{promotion.REPO}/actions/runs/{run}', notes)
        published = {'tag_name': tag, 'draft': False, 'prerelease': False, 'body': notes}
        with patch.object(promotion, 'release_snapshot', return_value=({'release_id': 7}, 'a' * 64)), \
             patch.object(promotion, 'promote_run') as retag, \
             patch.object(promotion, 'api', return_value=published), \
             patch.object(promotion.subprocess, 'run') as call:
            promotion.promote(tag, 'a' * 64, notes)
        retag.assert_not_called()
        self.assertEqual(json.loads(call.call_args.kwargs['input']), {'prerelease': False, 'body': notes})

    def test_omarchy_split_archive_retag_preserves_hashes(self):
        old = 'WSX-Omarchy-4.6.0-47494029732'
        new = 'WSX-Omarchy-4.6.0'
        manifest = {'distribution_id': 'WSX-omarchy', 'image_version': '4.6.0-47494029732',
                    'archive_format': 'tar.xz', 'asset_name': old + '-x86_64.rootfs.tar.xz',
                    'archive_parts': [{'size': 7, 'sha256': 'a' * 64}, {'size': 5, 'sha256': 'b' * 64}],
                    'compressed_size': 12, 'sha256': 'c' * 64, 'build_identity': 'd' * 64}
        records = {name: {'size': 1, 'sha256': 'e' * 64} for name in promotion.asset_names(manifest)}
        records.update(promotion.archive_assets(manifest))
        marker = {'schema_version': 1, 'build_identity': 'd' * 64, 'assets': records}
        with patch.object(promotion, 'validate'):
            updated, files = promotion.retag_payload(manifest, marker, new)
            archived, archived_files = promotion.retag_payload(updated, json.loads(files['completion.json']), old)
        self.assertEqual(updated['image_version'], '4.6.0')
        self.assertEqual(updated['sha256'], manifest['sha256'])
        self.assertEqual(updated['archive_parts'], manifest['archive_parts'])
        self.assertNotIn(old.encode(), files['SHA256SUMS'])
        self.assertIn((new + '-x86_64.rootfs.tar.xz.part01').encode(), files['SHA256SUMS'])
        self.assertEqual(archived, manifest)
        self.assertIn((old + '-x86_64.rootfs.tar.xz.part02').encode(), archived_files['SHA256SUMS'])

    def test_rotation_uses_old_artifact_run_and_archives_first(self):
        candidate = {'tag': 'WSX-Omarchy-4.6.0-222', 'source_commit': 'a' * 40}
        retained = {'tag': 'WSX-Omarchy-4.6.0', 'source_commit': 'b' * 40}
        def metadata(run):
            return {}, {}, {'build_inputs': {'inputs': {'run_id': run}}}
        with patch.object(promotion, 'metadata_for_retag', side_effect=[metadata('222'), metadata('111')]), \
             patch.object(promotion, 'optional_api', side_effect=[{'body': 'Old build', 'prerelease': True}, None]), \
             patch.object(promotion, 'release_snapshot', side_effect=[(retained, ''), (candidate, '')]), \
             patch.object(promotion, 'set_tag') as tags, \
             patch.object(promotion, 'relocate_release', return_value=[]) as releases:
            promotion.promote_run(candidate, 'New build')
        self.assertEqual([call.args[:2] for call in tags.call_args_list],
                         [('WSX-Omarchy-4.6.0-111', 'b' * 40), ('WSX-Omarchy-4.6.0', 'a' * 40)])
        self.assertEqual([call.args[3] for call in releases.call_args_list],
                         ['WSX-Omarchy-4.6.0-111', 'WSX-Omarchy-4.6.0'])
        self.assertEqual([call.kwargs['prerelease'] for call in releases.call_args_list], [True, False])

    def test_tag_only_review_derives_hashes_and_requires_explicit_attestation(self):
        manifest_bytes = b'{"candidate": true}'
        archive_sha = 'b' * 64
        manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
        snapshot = {'source_commit': 'a' * 40}

        def download(command, **kwargs):
            (Path(command[-1]) / 'manifest.json').write_bytes(manifest_bytes)

        with patch.object(promotion, 'release_snapshot', return_value=(snapshot, 'c' * 64)), \
             patch.object(promotion.subprocess, 'run', side_effect=download), \
             patch.object(promotion, 'stable_manifest', return_value={
                 'sha256': archive_sha, 'minimum_wsx_core_version': '0.2.3',
             }):
            report = promotion.review(self.tag, None, None, 'maintainer')
            hashes = {'archive_sha256': archive_sha, 'manifest_sha256': manifest_sha}
            self.assertEqual(report['verified_asset_hashes'], hashes)
            self.assertNotIn('manual_attestation', report)

            report = promotion.review(self.tag, None, None, 'maintainer', hardware_accepted=True)
            self.assertEqual(report['manual_attestation']['attested_by'], 'maintainer')
            for key, value in hashes.items():
                self.assertEqual(report['manual_attestation'][key], value)

            with self.assertRaisesRegex(ValueError, 'Acceptance hashes do not match'):
                promotion.review(self.tag, archive_sha, 'd' * 64, 'maintainer')

    def test_snapshot_changes_when_tag_moves(self):
        commit = {'type': 'commit', 'sha': 'a' * 40}
        responses = [
            {'full_name': promotion.REPO, 'private': False},
            {'tag_name': self.tag, 'id': 7, 'draft': False, 'prerelease': True},
            [{'id': 3, 'name': 'manifest.json', 'size': 1, 'state': 'uploaded', 'digest': 'sha256:' + 'b' * 64}],
            {'object': commit},
        ]
        with patch.object(promotion, 'api', side_effect=responses):
            _, first = promotion.release_snapshot(self.tag)
        commit['sha'] = 'c' * 40
        with patch.object(promotion, 'api', side_effect=responses):
            _, second = promotion.release_snapshot(self.tag)
        self.assertNotEqual(first, second)

    def test_changed_snapshot_stops_before_mutation(self):
        with patch.object(promotion, 'release_snapshot', return_value=({'release_id': 7}, 'b' * 64)), \
             patch.object(promotion.subprocess, 'run') as call:
            with self.assertRaisesRegex(ValueError, 'differs from the verified snapshot'):
                promotion.promote(self.tag, 'a' * 64, 'Stable notes')
            call.assert_not_called()

    def test_verified_snapshot_updates_prerelease_and_notes_together(self):
        notes = promotion.stable_release_notes({
            'tag': self.tag, 'graphics_stack': 'arch-system', 'source_commit': 'c' * 40,
            'verified_asset_hashes': {'archive_sha256': 'b' * 64},
        })
        self.assertIn(f'.\\wsx.exe --install {self.tag}', notes)
        self.assertNotIn('--pre-release', notes)
        published = {'tag_name': self.tag, 'draft': False, 'prerelease': False, 'body': notes}
        with patch.object(promotion, 'release_snapshot', return_value=({'release_id': 7}, 'a' * 64)), \
             patch.object(promotion, 'api', return_value=published) as api, \
             patch.object(promotion.subprocess, 'run') as call:
            promotion.promote(self.tag, 'a' * 64, notes)
            path = f'repos/{promotion.REPO}/releases/7'
            self.assertEqual(call.call_args.args[0], ['gh', 'api', '--method', 'PATCH', path, '--input', '-'])
            self.assertEqual(json.loads(call.call_args.kwargs['input']), {'prerelease': False, 'body': notes})
            api.assert_called_once_with(path)
