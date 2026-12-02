"""Run the whole analysis from the terminal (no approval / no MCP actions here).

    python run_pipeline.py
Writes outputs/weekly_pulse.md, fee_explainer.md, doc_entry.json, email_draft.txt, analysis.json
"""
from src.pipeline import run

if __name__ == "__main__":
    r = run()
    ins = r["insights"]
    print(f"\nReviews analysed: {r['stats']['reviews']} ({r['stats']['date_from']} – {r['stats']['date_to']})")
    print(f"Clustering: {ins['clustering']}")
    print("\nAll themes:")
    for t in ins["themes"]:
        print(f"  {t['rank']}. {t['name']} — {t['count']} reviews ({t['share_pct']}%), {t['avg_rating']}★, {t['trend']['direction']}")
    print("\nQuotes:")
    for q in ins["quotes"]:
        print(f"  [{q['theme']}] {q['text']}")
    fee = ins["fee_issue"]
    print(f"\nFee issue: {fee['label'] if fee else 'none found'}")
    if fee:
        print(f"  {fee['confusion_summary']}")
    print("\n" + r["pulse"]["markdown"])
    print(f"\n({r['pulse']['word_count']} words)")
    if r["explainer"]:
        print("\n" + r["explainer"]["markdown"])
    print("\nSaved to outputs/. Run the app to approve the MCP actions:  streamlit run app.py")
