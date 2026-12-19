"""Regression checks for CI artifact retention and duplicate upload policy."""
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]

class CiRetentionTests(unittest.TestCase):
    def test_artifact_retention(self):
        for name in ("ci.yml","buildroot.yml","hardware-feasibility.yml"):
            content=(ROOT/".github/workflows"/name).read_text()
            for block in content.split("uses: actions/upload-artifact@v4")[1:]:
                self.assertIn("retention-days:",block.split("      - ",1)[0],name)
        ci=(ROOT/".github/workflows/ci.yml").read_text()
        self.assertIn("if: matrix.os == 'ubuntu-latest'",ci)
        self.assertIn("windows-latest",ci)
        self.assertIn("cancel-in-progress: true",ci)
        br=(ROOT/".github/workflows/buildroot.yml").read_text()
        self.assertNotIn("'firmware/**'",br)
        # Manual-only CI is an explicit temporary project policy.
        for name in ("ci.yml", "buildroot.yml", "kernel.yml", "hardware-feasibility.yml"):
            workflow=(ROOT/".github/workflows"/name).read_text()
            triggers=workflow.split("\non:\n",1)[1].split("\nconcurrency:",1)[0].split("\njobs:",1)[0]
            self.assertIn("  workflow_dispatch:",triggers,name)
            self.assertNotRegex(triggers,r"(?m)^  (push|pull_request|schedule):",name)
        self.assertNotIn("'pmw/**'",br)
        self.assertIn("cancel-in-progress: true",br)
