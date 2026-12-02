"""Offline tests: data cleaning, clustering limits, quotes, fee detection, output limits, MCP payload fields."""
import re

from src import generate
from src.data import load_reviews, scrub_pii
from src.pipeline import run

URL = re.compile(r"https?://\S+")


def test_pii_is_masked():
    t = scrub_pii("mail a.b@x.com call 9876543210 pan ABCDE1234F acct 123456789012345")
    assert "@" not in t and "9876543210" not in t and "ABCDE1234F" not in t and "123456789012345" not in t


def test_load_filters_window_and_masks(fixture_csv):
    df = load_reviews(fixture_csv, weeks=12)
    assert len(df) > 300
    assert df["text"].str.contains("@example.com").sum() == 0
    span_days = (df["date"].max() - df["date"].min()).days
    assert span_days <= 12 * 7


def test_full_pipeline_offline(fixture_csv):
    r = run(fixture_csv, save=False)
    ins = r["insights"]
    # Step 1
    assert 3 <= len(ins["themes"]) <= 5
    assert len(ins["top_themes"]) == 3
    assert [t["rank"] for t in ins["top_themes"]] == [1, 2, 3]
    assert len(ins["quotes"]) == 3
    texts = load_reviews(fixture_csv)["text"].tolist()
    for q in ins["quotes"]:                       # quotes are real (verbatim prefix of an actual review)
        stem = q["text"].replace(" …", "")
        assert any(t.startswith(stem[:60]) for t in texts)
    assert ins["fee_issue"]["fee_id"] == "dp_charges"
    assert ins["fee_issue"]["matching_reviews"] > 20
    # Step 2
    assert r["pulse"]["word_count"] <= 250
    md = r["pulse"]["markdown"]
    assert "**Top themes**" in md and "**Key observation:**" in md and md.count("> \"") == 3
    assert len(re.findall(r"^\d\. ", md.split("**Action ideas**")[1], re.M)) == 3
    # Step 3
    ex = r["explainer"]
    assert 1 <= len(ex["bullets"]) <= 6
    assert len(ex["sources"]) == 2 and all(s["url"].startswith("https://") for s in ex["sources"])
    assert "Last checked:" in ex["markdown"]
    # MCP payloads
    entry = r["doc_entry"]
    assert set(entry) == {"date", "top_themes", "weekly_pulse", "identified_fee_issue", "explanation_bullets", "source_links"}
    assert r["email"]["subject"].startswith("Weekly Product Pulse + Customer Clarification — ")
    assert "WEEKLY PRODUCT PULSE" in r["email"]["body"] and "SUPPORT SNIPPET" in r["email"]["body"]


def test_explainer_facts_only_from_knowledge_file(fixture_csv):
    from src.config import get_fee_kb
    r = run(fixture_csv, save=False)
    facts = set(get_fee_kb()["fees"]["dp_charges"]["facts"])
    assert all(b in facts for b in r["explainer"]["bullets"])


def test_word_count_helper():
    assert generate.word_count("**Hello** world, ₹20 fee.") == 4


def test_llm_paths_with_mock(monkeypatch, fixture_csv):
    """Simulate Groq JSON replies to exercise the LLM branches without internet."""
    from src import insights, llm

    def fake_chat_json(system, user, **kw):
        if "label clusters" in system:
            ids = sorted({int(m) for m in re.findall(r"CLUSTER (\d+)", user)})
            return {"themes": [{"cluster": c, "name": f"Theme {c}", "description": "desc", "sentiment": "mixed"} for c in ids]}
        if "pick user quotes" in system:
            out = []
            for block in user.split("THEME: ")[1:]:
                name = block.split("\n", 1)[0]
                rid = re.search(r"- (R\d+)", block).group(1)
                out.append({"theme": name, "rid": rid})
            return {"quotes": out}
        if "mention fees" in system:
            return {"fee_id": "dp_charges", "confusion_summary": "Users think DP charges on selling are hidden.", "evidence_rids": ["R1", "R2"]}
        if "weekly internal product pulse" in system:
            return {"theme_lines": ["a", "b", "c"], "key_observation": "Crashes are rising.", "actions": ["x", "y", "z", "extra"]}
        if "customer-support explanation" in system:
            return {"fact_ids": [0, 1, 3, 99], "title": "Why selling shares has a DP charge"}
        raise AssertionError(system)

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    monkeypatch.setattr(insights.llm, "chat_json", fake_chat_json)
    r = run(fixture_csv, save=False)
    assert r["insights"]["fee_issue"]["confusion_summary"].startswith("Users think")
    assert r["pulse"]["pieces"]["actions"] == ["x", "y", "z"]
    assert r["explainer"]["title"] == "Why selling shares has a DP charge"
    assert len(r["explainer"]["bullets"]) == 3          # invalid id 99 dropped
