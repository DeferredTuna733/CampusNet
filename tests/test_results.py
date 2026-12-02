import unittest
from connection_results import describe


class ResultTests(unittest.TestCase):
    def test_network_available_without_submission_is_not_new_login(self):
        result = describe(['ping baidu.com 收到回复', '[RESULT:ALREADY_ONLINE]'], 0)
        self.assertIn('不能证明', result)

    def test_explicit_submission_result(self):
        self.assertIn('已提交认证', describe(['[RESULT:SUBMITTED_ONLINE]'], 0))

    def test_last_result_wins_when_cleanup_times_out(self):
        result = describe(['[RESULT:SUBMITTED_ONLINE]', '[RESULT:PROCESS_TIMEOUT]'], 1)
        self.assertIn('保护时限', result)

    def test_missing_result_does_not_claim_authentication_success(self):
        self.assertIn('未获得明确结果', describe(['ping联网检查通过'], 0))
