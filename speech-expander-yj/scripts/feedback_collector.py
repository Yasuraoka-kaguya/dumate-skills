# -*- coding: utf-8 -*-
"""
返工率追踪闭环 - 收集用户反馈并回流优化风格库
版本: v1.1.0
设计方法: 灰度决策 + 六维分工-维度2(偏好形成追踪)

功能:
1. 产物末尾自动附加反馈收集区
2. 记录风格准确度、意图匹配度、修改次数
3. 数据回流到feedback数据库，用于优化风格指纹
4. 定期生成风格优化建议报告
"""

import os
import sys
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

# 技能根目录
SKILL_ROOT = Path(__file__).parent.parent
FEEDBACK_DIR = SKILL_ROOT / "feedback"
FEEDBACK_DB = FEEDBACK_DIR / "feedback_db.json"


class FeedbackCollector:
    """
    返工率追踪闭环系统
    
    收集每次生成后的用户反馈，积累数据后生成风格优化建议。
    """
    
    # 反馈维度定义
    FEEDBACK_DIMENSIONS = {
        'style_accuracy': {
            'name': '风格准确度',
            'description': 'AI生成的讲话稿是否准确反映了领导的说话风格和语气',
            'scale': (1, 5),
            'weight': 0.35,  # 权重最高
        },
        'intent_match': {
            'name': '意图匹配度',
            'description': '扩写后的内容是否准确传达了领导的原始意图',
            'scale': (1, 5),
            'weight': 0.30,
        },
        'revision_count': {
            'name': '人工修改次数',
            'description': '从AI初稿到最终定稿，人工修改了多少处',
            'scale': (0, 20),  # 0=无需修改，20=几乎重写
            'weight': 0.20,
            'inverse': True,  # 越低越好
        },
        'time_saved': {
            'name': '时间节省',
            'description': '相比纯人工撰写，节省了多少时间（分钟）',
            'scale': (0, 240),
            'weight': 0.15,
        },
    }
    
    # 返工率评级标准
    REWORK_TIERS = {
        'excellent': {'score_range': (4.5, 5.0), 'label': '优秀', 'revision_threshold': 2},
        'good': {'score_range': (3.5, 4.5), 'label': '良好', 'revision_threshold': 5},
        'acceptable': {'score_range': (2.5, 3.5), 'label': '可接受', 'revision_threshold': 10},
        'needs_improvement': {'score_range': (0, 2.5), 'label': '需改进', 'revision_threshold': 15},
    }
    
    def __init__(self):
        self.feedback_dir = FEEDBACK_DIR
        self.feedback_dir.mkdir(parents=True, exist_ok=True)
        self.db = self._load_db()
    
    def _load_db(self) -> Dict:
        """加载反馈数据库"""
        if FEEDBACK_DB.exists():
            with open(FEEDBACK_DB, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {'records': [], 'style_stats': {}, 'version': '1.1.0'}
    
    def _save_db(self):
        """保存反馈数据库"""
        with open(FEEDBACK_DB, 'w', encoding='utf-8') as f:
            json.dump(self.db, f, ensure_ascii=False, indent=2)
    
    def generate_feedback_section(self, speech_id, style_profile, speech_type) -> str:
        """
        生成反馈收集区Markdown文本（附加在产物末尾）
        
        Returns:
            str: Markdown格式的反馈区
        """
        dimensions_md = []
        for key, dim in self.FEEDBACK_DIMENSIONS.items():
            min_val, max_val = dim['scale']
            if key == 'revision_count':
                scale_hint = f"（0=无需修改，{max_val}=几乎重写）"
            elif key == 'time_saved':
                scale_hint = f"（0=未节省时间，{max_val}=节省4小时）"
            else:
                scale_hint = f"（{min_val}=很差，{max_val}=很好）"
            
            dimensions_md.append(
                f"- **{dim['name']}**：_____ {scale_hint}\n"
                f"  > {dim['description']}"
            )
        
        feedback_md = f"""

---

## 【用户反馈区】AI扩写效果评估

> 讲话ID: {speech_id}
> 使用风格: {style_profile}
> 讲话类型: {speech_type}
> 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

请根据实际使用情况填写以下评分，您的反馈将帮助我们持续优化AI扩写质量：

### 核心评分（必填）
{"\n".join(dimensions_md)}

### 具体问题（选填）
- **最满意的段落**：_________________________
- **最需要修改的段落**：_________________________
- **风格偏差描述**（如有）：_________________________
- **其他建议**：_________________________

### 返工情况
- [ ] 直接可用，无需修改
- [ ] 小幅润色（修改≤3处）
- [ ] 中度修改（修改4-10处）
- [ ] 大幅重写（修改>10处）

---

**感谢您的反馈！数据将匿名用于优化风格指纹库。**

"""
        return feedback_md
    
    def record_feedback(self, speech_id: str, style_profile: str, speech_type: str,
                       scores: Dict[str, float], notes: str = "") -> Dict:
        """
        记录一次反馈
        
        Args:
            speech_id: 讲话唯一标识
            style_profile: 使用的风格
            speech_type: 讲话类型
            scores: 各维度评分 {'style_accuracy': 4.5, 'intent_match': 4.0, ...}
            notes: 备注
            
        Returns:
            dict: 本次反馈记录 + 统计更新
        """
        record = {
            'id': speech_id,
            'timestamp': datetime.now().isoformat(),
            'style_profile': style_profile,
            'speech_type': speech_type,
            'scores': scores,
            'notes': notes,
        }
        
        self.db['records'].append(record)
        
        # 更新风格统计
        if style_profile not in self.db['style_stats']:
            self.db['style_stats'][style_profile] = {
                'count': 0,
                'avg_style_accuracy': 0,
                'avg_intent_match': 0,
                'avg_revision_count': 0,
                'avg_time_saved': 0,
                'total_score': 0,
                'records': [],
            }
        
        stats = self.db['style_stats'][style_profile]
        stats['count'] += 1
        stats['records'].append(scores)
        
        # 重新计算平均值
        for dim in ['style_accuracy', 'intent_match', 'revision_count', 'time_saved']:
            if dim in scores:
                values = [r.get(dim, 0) for r in stats['records']]
                stats[f'avg_{dim}'] = round(sum(values) / len(values), 2)
        
        # 计算综合得分（加权）
        total_score = 0
        total_weight = 0
        for dim_key, dim_def in self.FEEDBACK_DIMENSIONS.items():
            if dim_key in scores:
                score = scores[dim_key]
                if dim_def.get('inverse'):
                    # 反向指标（越低越好），转换为正向
                    min_val, max_val = dim_def['scale']
                    score = max_val - score
                normalized = score / dim_def['scale'][1]  # 归一化到0-1
                total_score += normalized * dim_def['weight']
                total_weight += dim_def['weight']
        
        stats['total_score'] = round(total_score / total_weight, 3) if total_weight > 0 else 0
        
        self._save_db()
        
        return {
            'record': record,
            'style_stats': stats,
            'tier': self._get_tier(stats['total_score']),
        }
    
    def _get_tier(self, score: float) -> str:
        """根据综合得分判断返工率评级"""
        for tier_name, tier_def in self.REWORK_TIERS.items():
            min_s, max_s = tier_def['score_range']
            if min_s <= score <= max_s:
                return tier_name
        return 'needs_improvement'
    
    def generate_optimization_report(self, style_profile: Optional[str] = None) -> str:
        """
        生成风格优化建议报告
        
        Args:
            style_profile: 指定风格（None则生成全局报告）
            
        Returns:
            str: Markdown格式的报告
        """
        if style_profile:
            stats = self.db['style_stats'].get(style_profile)
            if not stats or stats['count'] == 0:
                return f"# 风格优化报告：{style_profile}\n\n> 暂无反馈数据，请先使用该风格生成讲话稿并收集反馈。"
        else:
            # 全局报告
            stats = {
                'count': sum(s['count'] for s in self.db['style_stats'].values()),
                'styles': self.db['style_stats'],
            }
        
        report = ["# AI扩写质量报告与优化建议\n"]
        report.append(f"> 统计时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report.append(f"> 总反馈次数: {stats['count'] if isinstance(stats, dict) and 'count' in stats else 'N/A'}\n")
        
        if isinstance(stats, dict) and 'styles' in stats:
            # 全局报告
            report.append("## 各风格表现排名\n")
            report.append("| 风格 | 使用次数 | 综合得分 | 评级 | 建议 |")
            report.append("|------|---------|---------|------|------|")
            
            sorted_styles = sorted(
                stats['styles'].items(),
                key=lambda x: x[1].get('total_score', 0),
                reverse=True
            )
            
            for style_name, style_stats in sorted_styles:
                tier = self._get_tier(style_stats.get('total_score', 0))
                tier_label = self.REWORK_TIERS.get(tier, {}).get('label', '未知')
                
                if tier == 'excellent':
                    advice = '保持现状，可作为标杆风格'
                elif tier == 'good':
                    advice = '微调细节，关注style_accuracy维度'
                elif tier == 'acceptable':
                    advice = '需要补充更多该领导样本，提升风格准确度'
                else:
                    advice = '风格指纹偏差较大，建议重新提取或人工校准'
                
                report.append(
                    f"| {style_name} | {style_stats['count']} | "
                    f"{style_stats.get('total_score', 0):.2f} | {tier_label} | {advice} |"
                )
        else:
            # 单风格报告
            report.append(f"## 风格：{style_profile}\n")
            report.append(f"- 使用次数: {stats['count']}")
            report.append(f"- 综合得分: {stats.get('total_score', 0):.2f}/1.0")
            report.append(f"- 评级: {self.REWORK_TIERS.get(self._get_tier(stats.get('total_score', 0)), {}).get('label', '未知')}")
            report.append(f"- 平均风格准确度: {stats.get('avg_style_accuracy', 0):.1f}/5.0")
            report.append(f"- 平均意图匹配度: {stats.get('avg_intent_match', 0):.1f}/5.0")
            report.append(f"- 平均修改次数: {stats.get('avg_revision_count', 0):.1f}处")
            report.append(f"- 平均节省时间: {stats.get('avg_time_saved', 0):.0f}分钟\n")
            
            # 优化建议
            report.append("## 优化建议\n")
            
            if stats.get('avg_style_accuracy', 0) < 3.5:
                report.append("1. **风格准确度偏低**: 建议上传更多该领导历史讲话稿，重新提取风格指纹")
                report.append("   - 当前样本可能不足以覆盖该领导的完整表达习惯")
                report.append("   - 建议收集不同场合（表彰/检查/动员/汇报）的讲话稿各2-3篇")
            
            if stats.get('avg_intent_match', 0) < 3.5:
                report.append("2. **意图匹配度偏低**: 建议在Phase 0增加更多确认问题")
                report.append("   - 提纲过于简略时，AI推断容易偏离")
                report.append("   - 建议增加'本次讲话最想强调的几件事'确认项")
            
            if stats.get('avg_revision_count', 0) > 8:
                report.append("3. **修改次数偏多**: 建议降低auto_level，增加AI推断标注")
                report.append("   - 当前AI推断比例可能过高，导致需要大量人工修正")
                report.append("   - 建议切换为medium或low自动模式")
            
            if stats.get('avg_time_saved', 0) < 60:
                report.append("4. **时间节省不足**: 扩写效率未达预期")
                report.append("   - 目标15-30分钟/篇，实际节省不足1小时")
                report.append("   - 建议检查Phase 1解析质量，减少AI推断错误")
        
        report.append("\n---\n")
        report.append("**数据驱动优化**: 本报告基于实际用户反馈生成，建议每使用10次后查看一次。")
        
        return "\n".join(report)
    
    def append_feedback_to_docx(self, docx_path: str, speech_id: str,
                                style_profile: str, speech_type: str) -> str:
        """
        将反馈区附加到现有Word文档
        
        Returns:
            str: 修改后的文件路径
        """
        try:
            from docx import Document
            from docx.shared import Pt, RGBColor
            from docx.oxml.ns import qn
        except ImportError:
            print("[错误] 需要python-docx库")
            return docx_path
        
        doc = Document(docx_path)
        
        # 添加分隔线
        doc.add_paragraph()
        sep = doc.add_paragraph()
        sep_run = sep.add_run("━" * 40)
        sep_run.font.color.rgb = RGBColor(128, 128, 128)
        
        # 添加反馈区标题
        title = doc.add_paragraph()
        title_run = title.add_run("【用户反馈区】AI扩写效果评估")
        title_run.font.name = '黑体'
        title_run.font.size = Pt(16)
        title_run.font.bold = True
        title_run._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
        
        # 添加元信息
        meta = doc.add_paragraph()
        meta_run = meta.add_run(
            f"讲话ID: {speech_id}\n"
            f"使用风格: {style_profile}\n"
            f"讲话类型: {speech_type}\n"
            f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )
        meta_run.font.name = '仿宋'
        meta_run.font.size = Pt(12)
        meta_run.font.color.rgb = RGBColor(128, 128, 128)
        meta_run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
        
        # 添加评分维度
        for key, dim in self.FEEDBACK_DIMENSIONS.items():
            dim_para = doc.add_paragraph()
            dim_run = dim_para.add_run(f"• {dim['name']}：_____ ")
            dim_run.font.name = '仿宋'
            dim_run.font.size = Pt(14)
            dim_run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
            
            min_val, max_val = dim['scale']
            hint_run = dim_para.add_run(f"（{min_val}-{max_val}）")
            hint_run.font.name = '仿宋'
            hint_run.font.size = Pt(12)
            hint_run.font.color.rgb = RGBColor(128, 128, 128)
            hint_run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
            
            desc_para = doc.add_paragraph()
            desc_run = desc_para.add_run(f"  {dim['description']}")
            desc_run.font.name = '仿宋'
            desc_run.font.size = Pt(12)
            desc_run.font.color.rgb = RGBColor(128, 128, 128)
            desc_run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
        
        # 添加返工选项
        doc.add_paragraph()
        rework = doc.add_paragraph()
        rework_run = rework.add_run("返工情况：")
        rework_run.font.bold = True
        rework_run.font.name = '仿宋'
        rework_run.font.size = Pt(14)
        rework_run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
        
        options = [
            '□ 直接可用，无需修改',
            '□ 小幅润色（修改≤3处）',
            '□ 中度修改（修改4-10处）',
            '□ 大幅重写（修改>10处）',
        ]
        for opt in options:
            opt_para = doc.add_paragraph()
            opt_run = opt_para.add_run(opt)
            opt_run.font.name = '仿宋'
            opt_run.font.size = Pt(12)
            opt_run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
        
        # 保存
        output_path = docx_path.replace('.docx', '_with_feedback.docx')
        doc.save(output_path)
        
        return output_path


def main():
    """命令行入口"""
    import argparse
    
    parser = argparse.ArgumentParser(description='返工率追踪闭环')
    subparsers = parser.add_subparsers(dest='command')
    
    # record命令
    record_parser = subparsers.add_parser('record', help='记录反馈')
    record_parser.add_argument('--speech-id', required=True)
    record_parser.add_argument('--style', required=True)
    record_parser.add_argument('--type', required=True)
    record_parser.add_argument('--style-accuracy', type=float, required=True)
    record_parser.add_argument('--intent-match', type=float, required=True)
    record_parser.add_argument('--revision-count', type=float, required=True)
    record_parser.add_argument('--time-saved', type=float, required=True)
    record_parser.add_argument('--notes', default='')
    
    # report命令
    report_parser = subparsers.add_parser('report', help='生成优化报告')
    report_parser.add_argument('--style', help='指定风格（不指定则生成全局报告）')
    
    args = parser.parse_args()
    
    collector = FeedbackCollector()
    
    if args.command == 'record':
        scores = {
            'style_accuracy': args.style_accuracy,
            'intent_match': args.intent_match,
            'revision_count': args.revision_count,
            'time_saved': args.time_saved,
        }
        result = collector.record_feedback(
            speech_id=args.speech_id,
            style_profile=args.style,
            speech_type=args.type,
            scores=scores,
            notes=args.notes,
        )
        print(f"反馈已记录！")
        print(f"  风格: {args.style}")
        print(f"  综合得分: {result['style_stats']['total_score']:.2f}")
        print(f"  评级: {result['tier']}")
        
    elif args.command == 'report':
        report = collector.generate_optimization_report(args.style)
        print(report)
        
        # 保存报告
        report_path = FEEDBACK_DIR / f"optimization_report_{datetime.now().strftime('%Y%m%d')}.md"
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(report)
        print(f"\n报告已保存: {report_path}")
    
    else:
        parser.print_help()
    
    return 0


if __name__ == '__main__':
    sys.exit(main())
