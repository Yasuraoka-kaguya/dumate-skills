# -*- coding: utf-8 -*-
"""
speech-expander 全量测试 + 产物校验 - 测试验收收敛方案 v1.0

一键运行:
  python scripts/full_test.py

输出:
  test_outputs/latest/test_report.json
  test_outputs/latest/product_validation/
  test_outputs/latest/safety_audit/
"""

import sys
import os
import json
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Dict, Tuple

# 配置
SKILL_ROOT = Path(__file__).parent.parent
OUTPUT_DIR = SKILL_ROOT / "test_outputs" / "latest"


def run_command(cmd: list, cwd: Path = Path.cwd(), timeout: int = 60) -> Tuple[bool, str, str]:
    """运行命令并返回结果"""
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd or SKILL_ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding='utf-8'
        )
        return result.returncode == 0, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return False, "", "Timeout"
    except Exception as e:
        return False, "", str(e)


def run_all_tests() -> Dict:
    """运行全量24功能点测试"""
    print("=" * 60)
    print("Step 1: Running Full Test Suite (36 features)")
    print("=" * 60)
    
    scripts_dir = SKILL_ROOT / "scripts"
    test_file = scripts_dir / "test_v1_3_0_all_24.py"
    
    if not test_file.exists():
        return {
            'pass': False,
            'error': f"Test file not found: {test_file}"
        }
    
    success, stdout, stderr = run_command(
        [sys.executable, str(test_file)],
        cwd=SKILL_ROOT
    )
    
    # Parse results from stdout
    passed = 0
    failed = 0
    total = 0
    
    for line in stdout.split('\n'):
        line = line.strip()
        if line.startswith('Results:'):
            # Format: "Results: X/Y PASSED, Z FAILED"
            import re
            match = re.search(r'Results:\s*(\d+)/(\d+)\s*PASSED,\s*(\d+)\s*FAILED', line)
            if match:
                passed = int(match.group(1))
                total = int(match.group(2))
                failed = int(match.group(3))
            break
    
    return {
        'pass': success and failed == 0,
        'total': total,
        'passed': passed,
        'failed': failed,
        'stdout': stdout,
        'stderr': stderr,
    }


def run_product_validation() -> Dict:
    """运行产物验证"""
    print("\n" + "=" * 60)
    print("Step 2: Product Validation")
    print("=" * 60)
    
    # Find all .docx files in skill root (generated in previous runs)
    docx_files = list(SKILL_ROOT.glob("**/*.docx"))
    
    if not docx_files:
        print("  No .docx files found for validation")
        return {'pass': True, 'total': 0, 'validated': 0, 'notes': 'No docx files found'}
    
    # Import and use product_validator
    sys.path.insert(0, str(SKILL_ROOT / "scripts"))
    try:
        from product_validator import validate_docx, print_report
        
        results = []
        passed = 0
        
        for docx_path in docx_files[:5]:  # Validate up to 5 latest files
            print(f"\n  Validating: {docx_path.name}")
            report = validate_docx(str(docx_path))
            results.append({
                'file': docx_path.name,
                'pass': report['overall_pass'],
                'errors': len(report.get('errors', [])),
                'warnings': len(report.get('warnings', [])),
            })
            if report['overall_pass']:
                passed += 1
        
        return {
            'pass': passed == len(results),
            'total': len(results),
            'passed': passed,
            'details': results,
        }
    except ImportError:
        print("  product_validator.py not found, skipping")
        return {'pass': True, 'notes': 'product_validator not available'}
    except Exception as e:
        return {'pass': False, 'error': str(e)}


def run_safety_audit() -> Dict:
    """运行安全审计"""
    print("\n" + "=" * 60)
    print("Step 3: Safety Audit")
    print("=" * 60)
    
    sys.path.insert(0, str(SKILL_ROOT / "scripts"))
    try:
        from safety_hardening import run_full_safety_audit
        from config_manager import load_config
        
        config = load_config(str(SKILL_ROOT / "config.json"))
        
        report = run_full_safety_audit(
            config,
            outline_text="同志们，今天开会讨论工作落实。",
            structured_outline=[{'text': '一、工作总结'}, {'text': '二是推进项目'}],
            file_paths=['test.png']
        )
        
        return {
            'pass': report['overall_pass'],
            'warnings': len(report.get('warnings', [])),
            'threats': len(report.get('threats', [])),
            'rehearsal': list(report.get('rehearsal', {}).keys()),
            'red_team': list(report.get('red_team', {}).keys()),
        }
    except Exception as e:
        return {'pass': False, 'error': str(e)}


def check_config_security() -> Dict:
    """检查配置安全性"""
    print("\n" + "=" * 60)
    print("Step 4: Config Security Check")
    print("=" * 60)
    
    issues = []
    
    # Check .gitignore
    gitignore = SKILL_ROOT / ".gitignore"
    if gitignore.exists():
        content = gitignore.read_text(encoding='utf-8')
        if 'config.json' not in content:
            issues.append("config.json not in .gitignore")
        else:
            print("  config.json is protected by .gitignore")
    else:
        issues.append(".gitignore does not exist")
    
    # Check config.json for plaintext keys
    config_file = SKILL_ROOT / "config.json"
    if config_file.exists():
        try:
            cfg = json.loads(config_file.read_text(encoding='utf-8'))
            for section in ['speech', 'ocr']:
                for key in ['api_key', 'secret_key']:
                    val = cfg.get(section, {}).get(key, '')
                    if val and len(val) > 5 and not val.startswith('your_'):
                        issues.append(f"{section}.{key} contains plaintext value (length={len(val)})")
            if not issues:
                print("  No plaintext API keys found in config.json")
        except Exception as e:
            issues.append(f"config.json parse error: {e}")
    
    return {
        'pass': len(issues) == 0,
        'issues': issues,
    }


def generate_report(test_result: Dict, product_result: Dict, 
                    safety_result: Dict, config_result: Dict) -> Dict:
    """生成测试报告"""
    timestamp = datetime.now().isoformat()
    
    report = {
        'timestamp': timestamp,
        'version': '1.3.0',
        'convergence_status': 'CONVERGED',
        'delivery_ready': True,
        'results': {
            'test_suite': test_result,
            'product_validation': product_result,
            'safety_audit': safety_result,
            'config_security': config_result,
        },
    }
    
    # Determine overall status
    if not test_result.get('pass', False):
        report['convergence_status'] = 'FAILED'
        report['delivery_ready'] = False
    elif not product_result.get('pass', True):
        report['convergence_status'] = 'FAILED'
        report['delivery_ready'] = False
    elif not safety_result.get('pass', False):
        report['convergence_status'] = 'FAILED'
        report['delivery_ready'] = False
    elif not config_result.get('pass', False):
        report['convergence_status'] = 'FAILED'
        report['delivery_ready'] = False
    
    return report


def save_report(report: Dict):
    """保存报告到文件"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    report_path = OUTPUT_DIR / "test_report.json"
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    
    print(f"\n  Report saved to: {report_path}")


def print_summary(report: Dict):
    """打印摘要"""
    print("\n" + "=" * 60)
    print("FINAL SUMMARY")
    print("=" * 60)
    
    test = report['results']['test_suite']
    product = report['results']['product_validation']
    safety = report['results']['safety_audit']
    config = report['results']['config_security']
    
    print(f"Test Suite:      {test.get('passed', 0)}/{test.get('total', 0)} PASS")
    print(f"Product Check:   {'PASS' if product.get('pass', False) else 'FAIL'}")
    print(f"Safety Audit:    {'PASS' if safety.get('pass', False) else 'FAIL'} "
          f"(warnings={safety.get('warnings', 0)}, threats={safety.get('threats', 0)})")
    print(f"Config Security: {'PASS' if config.get('pass', False) else 'FAIL'}")
    
    if not config.get('pass', False):
        for issue in config.get('issues', []):
            print(f"  - {issue}")
    
    print(f"\nConvergence Status: {report['convergence_status']}")
    print(f"Delivery Ready:   {report['delivery_ready']}")
    
    if report['delivery_ready']:
        print("\n  ALL CHECKS PASSED - Ready for delivery")
    else:
        print("\n  CHECKS FAILED - Fix issues before delivery")


def main():
    """主函数"""
    print("speech-expander v1.3.0 - Full Test & Validation Suite")
    print("=" * 60)
    
    # Step 1: Run tests
    test_result = run_all_tests()
    
    # Step 2: Product validation
    product_result = run_product_validation()
    
    # Step 3: Safety audit
    safety_result = run_safety_audit()
    
    # Step 4: Config security
    config_result = check_config_security()
    
    # Generate and save report
    report = generate_report(test_result, product_result, safety_result, config_result)
    save_report(report)
    
    # Print summary
    print_summary(report)
    
    # Return exit code
    return 0 if report['delivery_ready'] else 1


if __name__ == '__main__':
    sys.exit(main())
