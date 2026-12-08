"""
离线单元测试：验证 V4 的 4 个核心 MCP 工具逻辑（无需消耗任何大模型 API Token）
"""
import tools_core


def main():
    print("=== Test 1: legal_kb_search (C07 严重违纪开除) ===")
    r1 = tools_core.legal_kb_search("公司以严重违反规章制度开除员工 民主程序 公示 举证责任", top_k=4)
    for item in r1["results"]:
        print(f"  [{item['relevance_score']}] {item['law_id']}")
    assert r1["hit_count"] >= 3, "知识库检索命中过少"

    print("\n=== Test 2: severance_calculator (C29 月薪5万干15年 双封顶) ===")
    r2 = tools_core.severance_calculator(monthly_salary=50000, work_years=15, dismissal_type="N", city="北京")
    print(" ", r2["formula"])
    print("  is_double_capped:", r2["is_double_capped"], "| n_months_effective:", r2["n_months_effective"])
    assert r2["is_double_capped"] is True and r2["n_months_effective"] == 12.0

    print("\n=== Test 3: severance_calculator (C24 干了3年半算4个月) ===")
    r3 = tools_core.severance_calculator(monthly_salary=10000, work_years=3.5, dismissal_type="N", city="北京")
    print(" ", r3["formula"])
    assert r3["n_months_effective"] == 4.0

    print("\n=== Test 4: rule_compliance_checker (验证拦截踩坑样本 + 实证排版校准) ===")
    bad_body = (
        "刚帮闺蜜踩过这个巨坑！首先公司这样绝对能赢，100%稳赢！\n\n"
        "需要留证清单的宝子扣1，私信我免费咨询。✅📌⚠️🔥"
    )
    r4 = tools_core.rule_compliance_checker("测试标题", bad_body, platform="小红书")
    print("  passed:", r4["passed"], "| violations:", len(r4["violations"]))
    for v in r4["violations"]:
        print("   -", v)
    assert r4["passed"] is False and r4["violation_count"] >= 5

    print("\n=== Test 5: web_case_search (离线优雅降级验证) ===")
    r5 = tools_core.web_case_search("北京 连续两次固定期限劳动合同 裁判口径")
    print("  provider:", r5["provider"])

    print("\nALL 5 OFFLINE TESTS PASSED!")


if __name__ == "__main__":
    main()
