import os
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run import claim_instance


@unittest.skipUnless(os.name == "nt", "Windows mutex only")
class SingleInstanceTests(unittest.TestCase):
    def test_second_process_name_is_rejected_and_lock_can_be_released(self):
        name = f"Local\\PlantMonitorTest_{uuid4().hex}"
        first = claim_instance(name)
        try:
            with self.assertRaisesRegex(RuntimeError, "đã chạy"):
                claim_instance(name)
        finally:
            first[0].CloseHandle(first[1])
        second = claim_instance(name)
        second[0].CloseHandle(second[1])
