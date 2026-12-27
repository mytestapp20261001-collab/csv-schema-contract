import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

import discover_tools as discovery

ROOT = Path(__file__).resolve().parents[1]

class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / 'docs/tool-discovery.json').read_text(encoding='utf-8'))
        self.inventory = json.loads((ROOT / 'docs/REPOSITORY_INVENTORY_50.json').read_text(encoding='utf-8'))
        self.catalog = json.loads((ROOT / 'docs/tool-catalog.json').read_text(encoding='utf-8'))
    def check(self, data=None):
        return discovery.validate(self.data if data is None else data, self.inventory, self.catalog)
    def test_exact_fixed_coverage(self):
        self.assertEqual(self.check(), [])
    def test_boolean_schema_version_is_rejected(self):
        self.data['schema_version'] = True
        self.assertTrue(self.check())

    def test_missing_duplicate_and_extra_tools_rejected(self):
        for entries in (self.data['tools'][:-1], self.data['tools']+[self.data['tools'][0]],
                        [self.data['tools'][0]]*50):
            data=copy.deepcopy(self.data);data['tools']=entries
            self.assertTrue(self.check(data))
    def test_identity_group_link_and_command_mutations_rejected(self):
        changes=[('repository_id',0),('repository','other/repo'),('guidance_group','maximal'),
                 ('source_revision','main'),('readme_url','https://example.test/'),('summary',''),
                 ('requirements',''),('skill_url','https://example.test/'),('category','unknown'),
                 ('external_network_at_runtime',True)]
        for field,value in changes:
            with self.subTest(field=field):
                data=copy.deepcopy(self.data);data['tools'][0][field]=value
                self.assertTrue(self.check(data))
        for key,value in [('argv',[]),('argv',['sh','-c','unsafe']),('expected_exit',True),('local_validation','')]:
            data=copy.deepcopy(self.data);data['tools'][0]['smoke'][key]=value
            self.assertTrue(self.check(data))
    def test_both_inventories_cannot_silently_change_fixed_identity(self):
        self.inventory['repositories'][0]['repository_id']=123
        self.data['tools'][0]['repository_id']=123
        self.catalog['tools'][0]['repository_id']=123
        self.assertIn('fixed inventory identity/group fingerprint changed',self.check())
    def test_search_is_case_insensitive_and_supports_category(self):
        self.assertEqual([e['slug'] for e in discovery.search(self.data['tools'],'COOKIE')],['cookie-scope-audit'])
        self.assertEqual(discovery.search(self.data['tools'],'definitely-no-match'),[])
        self.assertTrue(all(e['category']=='data' for e in discovery.search(self.data['tools'],category='data')))
    def test_frozen_offline_task_queries(self):
        # Manually constructed local simulations, not evidence of natural adoption.
        # Queries were frozen before inspection; three exposed missing core task
        # terms in metadata. Keep the same queries rather than tuning the search.
        cases = {
            'Content-Disposition': ['content-disposition-filename-kit'],
            'cookie scope': ['cookie-scope-audit'],
            'CORS preflight': ['cors-response-audit'],
            'Link pagination': ['http-link-header-kit'],
            'multipart boundary': ['multipart-boundary-fixtures'],
            'cache age': ['http-cache-age-lab'],
            'retry deadline': ['retry-budget-lab'],
            'csv schema': ['csv-schema-contract'],
            'zip traversal': ['zip-member-preflight'],
            'translation placeholders': ['translation-placeholder-contract'],
            'lsp edits': ['lsp-position-edit-kit'],
            'line endings': ['newline-policy-audit'],
            'newline CRLF': ['newline-policy-audit'],
            'source maps': ['source-map-reference-audit'],
            'SQLite foreign keys': ['sqlite-foreign-key-audit'],
            'mixed line endings': ['newline-policy-audit'],
            'source map .map': ['source-map-reference-audit'],
            'SQLite FK': ['sqlite-foreign-key-audit'],
            'CSV headers': ['csv-schema-contract'],
            'resize png': [],
            'production deploy': [],
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual([entry['slug'] for entry in discovery.search(
                    self.data['tools'], query)], expected)

    def test_trailing_question_mark_fallback_preserves_literal_matches_and_scope(self):
        cases = [
            ('newline LF?  ', None, ['newline-policy-audit']),
            ('SQLite foreign keys?', 'quality', ['sqlite-foreign-key-audit']),
            ('SQLite foreign keys?', 'filesystem', []),
            ('newline LF？  ', 'filesystem', ['newline-policy-audit']),
            ('SQLite foreign keys？', 'quality', ['sqlite-foreign-key-audit']),
            ('SQLite foreign keys？', 'filesystem', []),
            ('CSV headers？', 'data', ['csv-schema-contract']),
            ('?', None, ['playwright-run-audit']),
            ('？', None, []),
            ('newline LF??', None, []),
            ('newline LF？？', None, []),
            ('newline LF?？', None, []),
            ('newline LF？?', None, []),
            ('newline？ LF', None, []),
            ('newline? LF', None, []),
            ('source map .map.js', None, []),
        ]
        for query, category, expected in cases:
            with self.subTest(query=query, category=category):
                self.assertEqual([entry['slug'] for entry in discovery.search(
                    self.data['tools'], query, category)], expected)

        literal = {'slug': 'literal', 'summary': 'what?', 'category': 'data'}
        near = {'slug': 'near', 'summary': 'what', 'category': 'data'}
        self.assertEqual(discovery.search([literal, near], 'what?'), [literal])
        fullwidth_literal = {**literal, 'summary': 'what？'}
        self.assertEqual(discovery.search([fullwidth_literal, near], 'what？'), [fullwidth_literal])

    def test_cli_finds_literal_work_terms_within_category(self):
        cases = (
            ('Node --env-file', 'env-loader-audit', 'quality', 'data'),
            ('PRAGMA foreign_key_check', 'sqlite-foreign-key-audit', 'quality', 'data'),
            ('LSP position encoding', 'lsp-position-edit-kit', 'quality', 'data'),
            ('LSP same-start TextEdit', 'lsp-position-edit-kit', 'quality', 'data'),
            ('TextEdit insert same position', 'lsp-position-edit-kit', 'quality', 'data'),
            ('ordered same-start inserts', 'lsp-position-edit-kit', 'quality', 'data'),
            ('LSP same-start TextEdit？', 'lsp-position-edit-kit', 'quality', 'data'),
            ('Windows reserved names', 'portable-path-audit', 'filesystem', 'quality'),
            ('Windows reserved device names', 'portable-path-audit', 'filesystem', 'quality'),
            ('duplicate INI keys', 'ini-section-collision-audit', 'data', 'quality'),
            ('INI duplicate keys', 'ini-section-collision-audit', 'data', 'quality'),
            ('Protobuf unknown fields', 'protobuf-relay-preservation-lab', 'data', 'quality'),
            ('Protobuf unknown fields relay', 'protobuf-relay-preservation-lab', 'data', 'quality'),
            ('JUnit XML', 'junit-result-contract', 'quality', 'data'),
            ('JUnit XML counts', 'junit-result-contract', 'quality', 'data'),
            ('JSON Pointer exists', 'json-pointer-preflight', 'data', 'quality'),
            ('JSONL duplicate JSON keys', 'jsonl-stream-audit', 'data', 'quality'),
            ('malformed JSONL', 'jsonl-stream-audit', 'data', 'quality'),
            ('bad JSONL', 'jsonl-stream-audit', 'data', 'quality'),
            ('Git merge conflict markers', 'git-conflict-marker-audit', 'filesystem', 'quality'),
            ('Playwright missing shards', 'playwright-run-audit', 'quality', 'data'),
            ('Retry-After', 'retry-budget-lab', 'protocol', 'data'),
            ('Retry-After backoff', 'retry-budget-lab', 'protocol', 'data'),
            ('missing source map sources', 'source-map-reference-audit', 'filesystem', 'data'),
            ('broken symbolic links', 'symlink-scope-audit', 'filesystem', 'quality'),
            ('symbolic link loops', 'symlink-scope-audit', 'filesystem', 'quality'),
            ('hard links', 'hardlink-size-audit', 'filesystem', 'quality'),
            ('hard link allocation', 'hardlink-size-audit', 'filesystem', 'quality'),
            ('duplicate ZIP entries', 'zip-member-preflight', 'filesystem', 'quality'),
            ('TAR path traversal', 'tar-member-preflight', 'filesystem', 'quality'),
            ('TAR symlink escape', 'tar-member-preflight', 'filesystem', 'quality'),
            ('TAR duplicate destinations', 'tar-member-preflight', 'filesystem', 'quality'),
            ('HTTP redirect loop', 'redirect-chain-audit', 'protocol', 'filesystem'),
            ('HTTP redirect downgrade', 'redirect-chain-audit', 'protocol', 'filesystem'),
        )
        for query, expected_slug, category, other_category in cases:
            for args, expected in (([], [expected_slug]),
                                   (['--category', category], [expected_slug]),
                                   (['--category', other_category], [])):
                with self.subTest(query=query, args=args):
                    result = subprocess.run(
                        [sys.executable, '-B', str(ROOT / 'scripts/discover_tools.py'),
                         '--query', query, *args],
                        cwd=ROOT.parent, capture_output=True, encoding='utf-8', timeout=10,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    output = json.loads(result.stdout)
                    self.assertEqual([tool['slug'] for tool in output['tools']], expected)

    def test_cli_does_not_advertise_completion_item_edits(self):
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'scripts/discover_tools.py'),
             '--query', 'CompletionItem additionalTextEdits'],
            cwd=ROOT.parent, capture_output=True, encoding='utf-8', timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('lsp-position-edit-kit', [
            tool['slug'] for tool in json.loads(result.stdout)['tools']
        ])

    def test_cli_does_not_use_the_locale_default_for_catalog_files(self):
        for args, expected_slug in ((['--validate'], None),
                                    (['--query', 'cookie'], 'cookie-scope-audit')):
            with self.subTest(args=args):
                result = subprocess.run(
                    [sys.executable, '-B', '-X', 'warn_default_encoding',
                     '-W', 'error::EncodingWarning', str(ROOT / 'scripts/discover_tools.py'), *args],
                    cwd=ROOT.parent, capture_output=True, encoding='utf-8', timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                output = json.loads(result.stdout)
                if expected_slug is None:
                    self.assertTrue(output['valid'])
                    self.assertEqual(output['tool_count'], 50)
                else:
                    self.assertEqual([tool['slug'] for tool in output['tools']], [expected_slug])

    def test_cli_validation_and_search_from_other_directory(self):
        for args,count in [(['--query','cookie'],1),(['--query','CSV headers？','--category','data'],1),([],50)]:
            result=subprocess.run([sys.executable,'-B',str(ROOT/'scripts/discover_tools.py'),*args],cwd=ROOT.parent,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)['count'],count)
        result=subprocess.run([sys.executable,'-B',str(ROOT/'scripts/discover_tools.py'),'--validate'],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(json.loads(result.stdout)['valid'])

class ReleaseValidatorTests(unittest.TestCase):
    def test_release_validation_reads_repository_text_as_utf8(self):
        result = subprocess.run(
            [sys.executable, '-B', '-X', 'warn_default_encoding',
             '-W', 'error::EncodingWarning', str(ROOT / 'scripts/validate_release.py')],
            cwd=ROOT.parent, capture_output=True, encoding='utf-8', timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout),
                         {'tool': 'csv-schema-contract', 'valid': True, 'errors': []})


if __name__ == '__main__':
    unittest.main()
