# Pricing hypothesis (Week 5 product track)

This is a hypothesis, not a finding. Nothing here has been tested with a municipality.

**Who pays.** The district municipality, from the budget of the citizen-service desk (Beyaz Masa). Citizens never pay.

**How.** A monthly subscription per desk with an included number of conversations, and a per-conversation price above that. A monthly price fits public budgeting better than pure usage billing; the overage keeps heavy months from being a loss.

**How much (assumed).** 400 USD per month including 20,000 conversations; 0.01 USD per extra conversation.

**Against our measured cost.** The Week 4 run `run_v4_db` measured a mean list-price model cost of 0.001468 USD per task (`scripts/week4_cost_model.py`). If one conversation is about two tasks, 20,000 conversations cost about 59 USD in model calls, roughly 15% of the price. The overage price is about three times the model cost of a two-task conversation.

**What this ignores.** Hosting, the embedding index, support, and the human staff who still handle every ticket. The two-tasks-per-conversation figure and the 20,000 volume are guesses. Our real spend so far is 0 USD because development runs on a free tier, which would not cover production.

**What would test it.** One desk's actual monthly contact count and the share of contacts that are questions the documents answer; those two numbers decide whether the included volume and the price are in the right range.
