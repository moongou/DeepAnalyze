#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
测试目录（TOC）生成功能

测试 DOCX 和 PDF 的目录自动生成
"""

import tempfile
import os
from pathlib import Path

# 测试 Markdown 文本，包含多级标题
TEST_MARKDOWN = """# 第一部分：概述

这是一个概述部分，介绍本报告的背景和目的。

## 第一部分第一节：背景信息

提供一些背景信息...

### 小节 1.1.1

这是一个三级标题示例。

## 第一部分第二节：分析目标

描述分析目标...

# 第二部分：数据分析

本部分进行详细的数据分析。

## 第二部分第一节：数据概况

数据概况描述...

### 小节 2.1.1

更多细节...

## 第二部分第二节：关键发现

列出关键发现：

- 发现1
- 发现2
- 发现3

# 第三部分：结论与建议

总结报告内容。

## 建议1

第一条建议...

## 建议2

第二条建议...
"""


def test_docx_toc():
    """测试 DOCX 目录生成"""
    print("=" * 60)
    print("测试 DOCX 目录生成")
    print("=" * 60)
    
    try:
        from docx_utils import generate_docx
        
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = os.path.join(tmpdir, "test_with_toc.docx")
            
            # 生成带目录的 DOCX
            success = generate_docx(
                TEST_MARKDOWN,
                output_path,
                title="目录测试报告",
                add_table_of_contents=True
            )
            
            if success:
                file_size = os.path.getsize(output_path)
                print(f"✓ DOCX 生成成功")
                print(f"  - 文件路径: {output_path}")
                print(f"  - 文件大小: {file_size} 字节")
                
                # 验证文件是否有效
                from docx import Document
                doc = Document(output_path)
                paragraphs = doc.paragraphs
                print(f"  - 段落数: {len(paragraphs)}")
                
                # 检查是否包含目录标题
                has_toc_title = any("目" in p.text and "录" in p.text for p in paragraphs)
                print(f"  - 包含目录标题: {has_toc_title}")
                
                return True
            else:
                print("✗ DOCX 生成失败")
                return False
                
    except Exception as e:
        print(f"✗ DOCX 测试异常: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_pdf_toc():
    """测试 PDF 目录生成"""
    print("\n" + "=" * 60)
    print("测试 PDF 目录生成")
    print("=" * 60)
    
    try:
        from pdf_utils import generate_pdf
        
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = os.path.join(tmpdir, "test_with_toc.pdf")
            
            # 生成带目录的 PDF
            success = generate_pdf(
                TEST_MARKDOWN,
                output_path,
                title="目录测试报告",
                add_table_of_contents=True
            )
            
            if success:
                file_size = os.path.getsize(output_path)
                print(f"✓ PDF 生成成功")
                print(f"  - 文件路径: {output_path}")
                print(f"  - 文件大小: {file_size} 字节")
                return True
            else:
                print("✗ PDF 生成失败")
                return False
                
    except Exception as e:
        print(f"✗ PDF 测试异常: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_without_toc():
    """测试不生成目录的情况"""
    print("\n" + "=" * 60)
    print("测试不生成目录的情况")
    print("=" * 60)
    
    try:
        from docx_utils import generate_docx
        from pdf_utils import generate_pdf
        
        with tempfile.TemporaryDirectory() as tmpdir:
            # DOCX without TOC
            docx_path = os.path.join(tmpdir, "test_no_toc.docx")
            docx_success = generate_docx(
                TEST_MARKDOWN,
                docx_path,
                title="无目录报告",
                add_table_of_contents=False
            )
            
            # PDF without TOC
            pdf_path = os.path.join(tmpdir, "test_no_toc.pdf")
            pdf_success = generate_pdf(
                TEST_MARKDOWN,
                pdf_path,
                title="无目录报告",
                add_table_of_contents=False
            )
            
            if docx_success and pdf_success:
                print(f"✓ 无目录生成成功")
                return True
            else:
                print(f"✗ 无目录生成失败 (docx={docx_success}, pdf={pdf_success})")
                return False
                
    except Exception as e:
        print(f"✗ 无目录测试异常: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    print("\n开始测试目录（TOC）生成功能\n")
    
    # 运行测试
    docx_result = test_docx_toc()
    pdf_result = test_pdf_toc()
    no_toc_result = test_without_toc()
    
    # 汇总结果
    print("\n" + "=" * 60)
    print("测试总结")
    print("=" * 60)
    print(f"DOCX 目录测试: {'通过 ✓' if docx_result else '失败 ✗'}")
    print(f"PDF 目录测试:  {'通过 ✓' if pdf_result else '失败 ✗'}")
    print(f"无目录测试:    {'通过 ✓' if no_toc_result else '失败 ✗'}")
    
    all_passed = docx_result and pdf_result and no_toc_result
    print(f"\n总体结果: {'全部通过 ✓' if all_passed else '部分失败 ✗'}\n")
    
    exit(0 if all_passed else 1)
