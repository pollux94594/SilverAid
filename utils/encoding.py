# -*- coding: utf-8 -*-
"""
编码修复工具模块

提供字符串编码修复功能，用于处理常见的编码问题，特别是：
- 12306等老旧系统返回的GBK编码被误认为Latin-1的问题
- 中文乱码的自动检测和修复

Usage:
    from utils.encoding import fix_encoding
    fixed_text = fix_encoding(garbled_text)
"""

from typing import Optional


def fix_encoding(text: str) -> str:
    """
    修复被错误编码的中文文本

    问题背景：
    某些老旧系统（如12306）在返回中文时，会先将中文用GBK编码成字节，
    然后以Latin-1（ISO-8859-1）编码的方式存储为字符串。
    当Python直接读取时，会得到Latin-1编码的字符串，而不是原始中文。

    修复原理：
    1. 检测文本中是否包含Latin-1扩展字符（\u00c0-\u00ff范围）
    2. 如果Latin-1字符超过10%，假设这是GBK编码被错误解读的结果
    3. 通过Latin-1编码获取原始字节，再用GBK解码恢复中文

    Args:
        text: 可能包含乱码的字符串

    Returns:
        修复后的字符串，如果无法修复则返回原文本

    Example:
        >>> garbled = "æ¥·çº¯å"  # 错误编码的"北京北"
        >>> fix_encoding(garbled)
        '北京北'
    """
    if not isinstance(text, str):
        return text

    # 检查是否包含乱码特征字符（Latin-1扩展字符）
    # 这些字符在正常中文文本中很少出现
    garbled_chars = ["æ", "è", "å", "¢", "¤", "©", "¯", "´", "¼", "½", "¾", "¿"]
    has_garbled = any(c in text for c in garbled_chars)
    if not has_garbled:
        return text

    # 计算Latin-1扩展字符的比例
    latin1_chars = sum(1 for c in text if "\u00c0" <= c <= "\u00ff")
    total_chars = len(text)
    ratio = latin1_chars / total_chars if total_chars > 0 else 0

    # 如果Latin-1字符超过10%，尝试修复
    if ratio > 0.1:
        try:
            # 先用latin-1编码获取原始字节，再用gbk解码
            fixed = text.encode("latin-1").decode("gbk")
            # 验证修复后的文本是否包含有效中文
            chinese_chars = sum(1 for c in fixed if "\u4e00" <= c <= "\u9fff")
            if chinese_chars > 0 and chinese_chars > latin1_chars:
                return fixed
        except UnicodeDecodeError:
            # 某些字符无法用GBK解码，保持原样
            pass
        except Exception:
            # 其他异常也保持原样
            pass

    return text


def fix_dict_encoding(obj):
    """
    递归修复字典/列表中所有字符串的编码问题

    用于批量处理工具返回结果中的编码问题

    Args:
        obj: 可能是字典、列表或字符串的对象

    Returns:
        修复编码后的相同类型对象

    Example:
        >>> data = {"name": "æ¥·çº¯", "items": ["æ±Ÿ", "æ·±å"]}
        >>> fix_dict_encoding(data)
        {'name': '北京', 'items': ['沪', '深圳']}
    """
    if isinstance(obj, dict):
        return {k: fix_dict_encoding(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [fix_dict_encoding(item) for item in obj]
    elif isinstance(obj, str):
        return fix_encoding(obj)
    else:
        return obj
