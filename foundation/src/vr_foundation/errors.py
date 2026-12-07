"""使用者看得到的错误：英文和中文写在同一句里，测试匹配英文那半。"""
from __future__ import annotations


class UserError(Exception):
    def __init__(self, en: str, zh: str) -> None:
        self.en = en
        self.zh = zh
        super().__init__(f"{en} / {zh}")


class LedgerExportError(UserError):
    """导出或合并工作台台账失败。失败时不改已有文件。"""
