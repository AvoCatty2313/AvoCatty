import unittest
from unittest.mock import patch
import os
from core.windows_activity import search_windows_activity

class WindowsActivityTests(unittest.TestCase):
    @patch('core.windows_activity.os.name', 'posix')
    def test_refuses_non_windows(self):
        with self.assertRaisesRegex(RuntimeError, 'лише у Windows'):
            search_windows_activity('report', 7)

if __name__ == '__main__':
    unittest.main()
