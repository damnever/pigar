import sys
import os
import os.path
import unittest

from ..__main__ import cli

from click.testing import CliRunner

import json
from unittest.mock import AsyncMock, patch

from ..dist import FrozenRequirement, PyPIDistributions


class CliTests(unittest.TestCase):

    def setUp(self):
        self._pigar_project_root = os.path.join(os.path.dirname(__file__), "../..")
        self._pigar_requirements = os.path.join(
            self._pigar_project_root,
            "requirements",
            f"py{sys.version_info.major}.{sys.version_info.minor}.txt",
        )

        self.maxDiff = None

    def tearDown(self):
        pass

    def test_generate(self):
        project_path = os.path.join(self._pigar_project_root, "pigar")
        expected_requirements = self._pigar_requirements
        runner = CliRunner()
        with runner.isolated_filesystem():
            generated_requirement_file = "requirements.txt"
            result = runner.invoke(
                cli,
                [
                    "gen",
                    "--with-referenced-comments",
                    "--dont-show-differences",
                    "--exclude-glob",
                    "**/tests/data/*",
                    "--exclude-glob",
                    "**/_vendor/*",
                    "-f",
                    generated_requirement_file,
                    project_path,
                ],
            )
            self.assertEqual(result.exit_code, 0, result.output)
            expected = self._read_filelines(expected_requirements)
            actual = self._read_filelines(generated_requirement_file)
            self.assertEqual(len(expected), len(actual))
            for idx, line in enumerate(expected):
                line2 = actual[idx]
                if not line or line.startswith("#") or line.startswith("\n"):
                    self.assertEqual(line, line2)
                else:
                    parts1 = line.split("==")
                    parts2 = line2.split("==")
                    self.assertEqual(len(parts1), len(parts2))
                    self.assertEqual(parts1[0], parts2[0])

    def test_generate_exclude_package(self):
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("app.py", "w") as f:
                f.write("import click, colorama, nbformat\n")
            result = runner.invoke(
                cli,
                ["gen", "--exclude-package", "Click", "--exclude-package", "colorama"],
            )
            self.assertEqual(result.exit_code, 0, result.output)
            lines = self._read_filelines("requirements.txt")
            self.assertEqual(
                [line.split("==")[0] for line in lines if "==" in line],
                ["nbformat"],
            )

    def test_check(self):
        expected_requirements = self._pigar_requirements
        runner = CliRunner()
        result = runner.invoke(cli, ["check", "-f", expected_requirements])
        self.assertEqual(result.exit_code, 0, result.output)

    def test_search(self):
        runner = CliRunner()
        result = runner.invoke(cli, ["search", "requests", "mysql"])
        self.assertEqual(result.exit_code, 0, result.output)

    def test_check_requirements_preserves_extras(self):
        cases = [
            ('coverage[toml]==7.4.2', '7.4.3', 'coverage[toml]==7.4.3\n'),
            ('coverage[toml]>=7.4.2', None, 'coverage[toml]>=7.4.2\n'),
            ('coverage[sqlite,toml]==7.4.2', '7.4.3',
             'coverage[sqlite,toml]==7.4.3\n'),
            ('coverage[toml,sqlite]==7.4.2', '7.4.3',
             'coverage[sqlite,toml]==7.4.3\n'),
            ('coverage==7.4.2', '7.4.3', 'coverage==7.4.3\n'),
        ]
        for requirement, latest, expected in cases:
            with self.subTest(requirement=requirement, latest=latest):
                result, get_latest = self._check_requirement(
                    requirement, latest, 'requirements'
                )
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(result.output, expected)
                get_latest.assert_awaited_once_with(
                    'coverage', include_prereleases=False
                )

    def test_check_other_formats_preserve_extras(self):
        for output_format in ['json', 'table']:
            with self.subTest(output_format=output_format):
                result, _ = self._check_requirement(
                    'coverage[toml]==7.4.2', '7.4.3', output_format
                )
                self.assertEqual(result.exit_code, 0, result.output)
                if output_format == 'json':
                    self.assertEqual(json.loads(result.output), [{
                        'name': 'coverage[toml]',
                        'specifier': '==7.4.2',
                        'local_version': '7.4.2',
                        'latest_version': '7.4.3',
                    }])
                else:
                    self.assertIn('coverage[toml]', result.output)

    def _check_requirement(self, requirement, latest, output_format):
        runner = CliRunner()
        get_latest = AsyncMock(return_value=latest)
        with runner.isolated_filesystem():
            with open('requirements.txt', 'w', encoding='utf-8') as stream:
                stream.write(requirement + '\n')
            with patch('pigar.core.installed_distributions', return_value={
                'coverage': FrozenRequirement('coverage', '7.4.2')
            }), patch.object(
                PyPIDistributions, 'get_latest_distribution_version', get_latest
            ):
                result = runner.invoke(cli, [
                    'check', '-f', 'requirements.txt', '--format', output_format
                ])
        return result, get_latest

    def _read_filelines(self, path):
        with open(path, "r", encoding="utf-8") as f:
            return f.readlines()
