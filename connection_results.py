"""Stable result codes shared by the background task and configuration UI."""
import re

LABELS = {
    'SUBMITTED_ONLINE': '已提交认证，联网检测通过。',
    'ALREADY_ONLINE': '未提交认证，网络已可用；不能证明本次完成了登录。',
    'PAGE_TIMEOUT': '等待认证页就绪超时，未提交认证。',
    'SUBMITTED_OFFLINE': '已提交认证，但联网检测未通过。',
    'NOT_SUBMITTED_OFFLINE': '未提交认证，联网检测也未通过。',
    'NOT_SUBMITTED': '未完成认证提交，请查看日志中的原因。',
    'SUBMISSION_UNCONFIRMED_ONLINE': '已尝试认证，提交结果未确认；联网检测通过。',
    'SUBMISSION_UNCONFIRMED_OFFLINE': '已尝试认证，提交结果未确认；联网检测未通过。',
    'PROCESS_TIMEOUT': '后台任务超过保护时限，已结束并清理。',
    'BUSY': '已有认证任务运行，本次未执行。',
}


def describe(lines, exit_code):
    for line in reversed(lines):
        match = re.search(r'\[RESULT:([A-Z_]+)\]', line)
        if match and match.group(1) in LABELS:
            return LABELS[match.group(1)]
    return ('任务已结束，但未获得明确结果，请查看日志。' if exit_code == 0
            else '任务未成功完成，请查看启动日志及失败原因。')
