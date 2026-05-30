"""
Ratefluencer — Virality Prediction Engine
==========================================

Pre-publication virality scoring using XGBoost.
Takes a GeneratedContent script and outputs:
  - Virality Score (0–100)
  - Predicted views, likes, shares, saves
  - Per-feature breakdown explaining the score

Features extracted from script + trend metadata:
  hook_length          — shorter hooks score higher (sweet spot 8-15 words)
  hook_sentiment       — polarity of hook line
  hook_question        — bool: does hook end with ?
  hook_number          — bool: contains a number/stat
  story_length         — word count of story body
  insights_count       — number of insights (should be 3)
  cta_strength         — keyword match score for strong CTAs
  trend_score          — upstream ML trend score (0–100)
  trend_urgency        — breaking=3, rising=2, established=1
  niche_virality       — historical virality weight by niche
  caption_length       — instagram caption word count
  hashtag_count        — instagram hashtag count (sweet spot 10-15)
  linkedin_length      — linkedin post word count
  title_length         — thumbnail title word count (sweet spot 4-6)
  sentiment_compound   — overall script sentiment
  exclamation_count    — count of ! in full script
  content_angle_score  — how strong the content angle keyword match is
"""
from __future__ import annotations
import json, os, re, math, pickle
import numpy as np
from dataclasses import dataclass, field
from typing import Optional

try:
    from textblob import TextBlob
except ImportError:
    TextBlob = None

try:
    import xgboost as xgb
    from sklearn.preprocessing import MinMaxScaler
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import mean_absolute_error, r2_score
except ImportError:
    xgb = None

MODEL_PATH  = "virality_model.pkl"
SCALER_PATH = "virality_scaler.pkl"

# ---------------------------------------------------------------------------
# Niche virality weights (based on avg engagement rates per category)
# ---------------------------------------------------------------------------
NICHE_VIRALITY = {
    "artificial intelligence": 0.92,
    "creator economy":         0.88,
    "startups":                0.75,
    "finance":                 0.70,
    "technology":              0.68,
    "business":                0.65,
}

# CTA strength keywords
STRONG_CTA_KEYWORDS = {
    "follow", "subscribe", "comment", "share", "save", "like",
    "tell me", "drop", "tag", "dm", "link in bio", "watch till",
    "dont miss", "turn on", "hit the bell"
}

CONTENT_ANGLE_POWER_WORDS = {
    "mistake", "secret", "reveal", "broke", "changed", "nobody",
    "hidden", "truth", "actually", "really", "dead", "future",
    "vs", "beats", "wins", "fails", "hack", "trick", "fastest",
    "cheapest", "best", "worst", "first", "last", "only"
}

URGENCY_MAP = {"breaking": 3, "rising": 2, "established": 1}


# ---------------------------------------------------------------------------
# Feature extraction
# ---------------------------------------------------------------------------
@dataclass
class ViralityFeatures:
    hook_length:          float = 0.0
    hook_sentiment:       float = 0.0
    hook_question:        float = 0.0
    hook_number:          float = 0.0
    story_length:         float = 0.0
    insights_count:       float = 0.0
    cta_strength:         float = 0.0
    trend_score:          float = 0.0
    trend_urgency:        float = 0.0
    niche_virality:       float = 0.0
    caption_length:       float = 0.0
    hashtag_count:        float = 0.0
    linkedin_length:      float = 0.0
    title_length:         float = 0.0
    sentiment_compound:   float = 0.0
    exclamation_count:    float = 0.0
    content_angle_score:  float = 0.0

    def to_array(self) -> np.ndarray:
        return np.array([
            self.hook_length,
            self.hook_sentiment,
            self.hook_question,
            self.hook_number,
            self.story_length,
            self.insights_count,
            self.cta_strength,
            self.trend_score,
            self.trend_urgency,
            self.niche_virality,
            self.caption_length,
            self.hashtag_count,
            self.linkedin_length,
            self.title_length,
            self.sentiment_compound,
            self.exclamation_count,
            self.content_angle_score,
        ], dtype=np.float32)

    @classmethod
    def feature_names(cls) -> list[str]:
        return [
            "hook_length", "hook_sentiment", "hook_question", "hook_number",
            "story_length", "insights_count", "cta_strength",
            "trend_score", "trend_urgency", "niche_virality",
            "caption_length", "hashtag_count", "linkedin_length",
            "title_length", "sentiment_compound", "exclamation_count",
            "content_angle_score",
        ]


def _sentiment(text: str) -> float:
    if TextBlob is None or not text:
        return 0.0
    return TextBlob(text).sentiment.polarity


def extract_features(script: dict) -> ViralityFeatures:
    """
    script: a dict matching GeneratedContent.to_dict() structure
    """
    reel        = script.get("reel_script", {})
    linkedin    = script.get("linkedin", {})
    instagram   = script.get("instagram", {})
    thumbnail   = script.get("thumbnail", {})

    hook        = reel.get("hook", "")
    story       = reel.get("story", "")
    insights    = reel.get("insights", [])
    cta         = reel.get("cta", "")
    ig_caption  = instagram.get("caption", "")
    ig_hashtags = instagram.get("hashtags", [])
    li_post     = linkedin.get("post", "")
    thumb_title = thumbnail.get("title", "")
    content_angle = script.get("content_angle", "")
    niche       = script.get("niche", "").lower()

    hook_words  = hook.split()
    hook_len    = len(hook_words)

    # Hook length — bell curve centred at 12 words
    hook_length_score = math.exp(-0.5 * ((hook_len - 12) / 5) ** 2)

    # Hook sentiment
    hook_sent = _sentiment(hook)

    # Hook question
    hook_question = float(hook.strip().endswith("?"))

    # Hook has number/stat
    hook_number = float(bool(re.search(r"\d", hook)))

    # Story length — sweet spot 60-120 words
    story_wc = len(story.split())
    story_length_score = math.exp(-0.5 * ((story_wc - 90) / 40) ** 2)

    # Insights count — exactly 3 is ideal
    insights_score = min(len(insights), 5) / 3.0

    # CTA strength
    cta_lower = cta.lower()
    cta_hits  = sum(1 for kw in STRONG_CTA_KEYWORDS if kw in cta_lower)
    cta_strength = min(cta_hits / 2.0, 1.0)

    # Trend signals
    trend_score   = float(script.get("trend_score", 50)) / 100.0
    urgency_str   = script.get("urgency", "rising")
    trend_urgency = URGENCY_MAP.get(urgency_str, 2) / 3.0
    niche_vw      = NICHE_VIRALITY.get(niche, 0.65)

    # Instagram caption length — sweet spot 40-60 words
    ig_wc = len(ig_caption.split())
    caption_length_score = math.exp(-0.5 * ((ig_wc - 50) / 20) ** 2)

    # Hashtag count — sweet spot 10-12
    htag_count = len(ig_hashtags)
    hashtag_score = math.exp(-0.5 * ((htag_count - 11) / 4) ** 2)

    # LinkedIn length — sweet spot 150-200 words
    li_wc = len(li_post.split())
    linkedin_length_score = math.exp(-0.5 * ((li_wc - 175) / 50) ** 2)

    # Thumbnail title length — sweet spot 4-6 words
    title_wc = len(thumb_title.split())
    title_length_score = math.exp(-0.5 * ((title_wc - 5) / 2) ** 2)

    # Overall sentiment of full script
    full_text = f"{hook} {story} {' '.join(insights)} {cta}"
    sentiment_compound = _sentiment(full_text)

    # Exclamation count (normalised)
    excl_count = min(full_text.count("!") / 3.0, 1.0)

    # Content angle power word score
    angle_lower = content_angle.lower()
    angle_hits  = sum(1 for pw in CONTENT_ANGLE_POWER_WORDS if pw in angle_lower)
    angle_score = min(angle_hits / 2.0, 1.0)

    return ViralityFeatures(
        hook_length         = hook_length_score,
        hook_sentiment      = hook_sent,
        hook_question       = hook_question,
        hook_number         = hook_number,
        story_length        = story_length_score,
        insights_count      = insights_score,
        cta_strength        = cta_strength,
        trend_score         = trend_score,
        trend_urgency       = trend_urgency,
        niche_virality      = niche_vw,
        caption_length      = caption_length_score,
        hashtag_count       = hashtag_score,
        linkedin_length     = linkedin_length_score,
        title_length        = title_length_score,
        sentiment_compound  = sentiment_compound,
        exclamation_count   = excl_count,
        content_angle_score = angle_score,
    )


# ---------------------------------------------------------------------------
# Synthetic training data generator
# ---------------------------------------------------------------------------
def generate_training_data(n: int = 5000) -> tuple[np.ndarray, np.ndarray]:
    """
    Generates synthetic (features, virality_score) pairs.
    Virality score is a weighted combination of features + noise,
    mimicking real-world engagement signal relationships.
    """
    rng = np.random.default_rng(42)
    rows, labels = [], []

    for _ in range(n):
        f = ViralityFeatures(
            hook_length         = float(rng.beta(5, 2)),
            hook_sentiment      = float(rng.uniform(-0.3, 1.0)),
            hook_question       = float(rng.binomial(1, 0.4)),
            hook_number         = float(rng.binomial(1, 0.55)),
            story_length        = float(rng.beta(4, 2)),
            insights_count      = float(rng.choice([0.33, 0.67, 1.0, 1.33], p=[0.1, 0.2, 0.6, 0.1])),
            cta_strength        = float(rng.beta(3, 3)),
            trend_score         = float(rng.beta(4, 2)),
            trend_urgency       = float(rng.choice([0.33, 0.67, 1.0], p=[0.2, 0.5, 0.3])),
            niche_virality      = float(rng.choice(list(NICHE_VIRALITY.values()))),
            caption_length      = float(rng.beta(5, 2)),
            hashtag_count       = float(rng.beta(5, 2)),
            linkedin_length     = float(rng.beta(4, 2)),
            title_length        = float(rng.beta(5, 2)),
            sentiment_compound  = float(rng.uniform(-0.5, 1.0)),
            exclamation_count   = float(rng.beta(2, 5)),
            content_angle_score = float(rng.beta(3, 3)),
        )

        # Ground truth: weighted formula + interaction terms + noise
        raw = (
            0.20 * f.trend_score +
            0.15 * f.hook_length +
            0.12 * f.niche_virality +
            0.10 * f.trend_urgency +
            0.08 * f.hook_number +
            0.07 * f.content_angle_score +
            0.06 * f.cta_strength +
            0.05 * f.hook_question +
            0.05 * f.story_length +
            0.04 * f.insights_count * 0.75 +  # penalise != 3
            0.03 * f.caption_length +
            0.03 * f.hashtag_count +
            0.02 * f.linkedin_length +
            # Interaction: breaking trend + strong hook = bonus
            0.05 * f.trend_urgency * f.hook_length +
            # Penalty for negative sentiment
            -0.05 * max(0.0, -f.hook_sentiment) +
            float(rng.normal(0, 0.04))   # noise
        )
        score = float(np.clip(raw * 100, 0, 100))
        rows.append(f.to_array())
        labels.append(score)

    return np.array(rows, dtype=np.float32), np.array(labels, dtype=np.float32)


# ---------------------------------------------------------------------------
# Train + save model
# ---------------------------------------------------------------------------
def train_model(n_samples: int = 5000) -> tuple:
    print(f"[ViralityModel] Generating {n_samples} synthetic training samples...")
    X, y = generate_training_data(n_samples)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    model = xgb.XGBRegressor(
        n_estimators     = 400,
        max_depth        = 5,
        learning_rate    = 0.05,
        subsample        = 0.8,
        colsample_bytree = 0.8,
        reg_alpha        = 0.1,
        reg_lambda       = 1.0,
        random_state     = 42,
        verbosity        = 0,
    )

    print("[ViralityModel] Training XGBoost...")
    model.fit(X_train, y_train)

    preds = model.predict(X_test)
    mae   = mean_absolute_error(y_test, preds)
    r2    = r2_score(y_test, preds)
    print(f"[ViralityModel] Test MAE: {mae:.2f}  |  R²: {r2:.4f}")

    with open(MODEL_PATH, "wb") as f:
        pickle.dump(model, f)
    print(f"[ViralityModel] Model saved → {MODEL_PATH}")

    return model, mae, r2


def load_model():
    if not os.path.exists(MODEL_PATH):
        print("[ViralityModel] No saved model found — training now...")
        model, _, _ = train_model()
        return model
    with open(MODEL_PATH, "rb") as f:
        return pickle.load(f)


# ---------------------------------------------------------------------------
# Prediction output
# ---------------------------------------------------------------------------
@dataclass
class ViralityResult:
    trend_phrase:     str
    virality_score:   float          # 0–100
    predicted_views:  int
    predicted_likes:  int
    predicted_shares: int
    predicted_saves:  int
    top_factors:      list[dict]     # [{"feature": ..., "impact": ..., "value": ...}]
    weak_factors:     list[dict]
    verdict:          str            # "🔥 High", "📈 Medium", "📉 Low"

    def to_dict(self) -> dict:
        return {
            "trend_phrase":     self.trend_phrase,
            "virality_score":   self.virality_score,
            "predicted_views":  self.predicted_views,
            "predicted_likes":  self.predicted_likes,
            "predicted_shares": self.predicted_shares,
            "predicted_saves":  self.predicted_saves,
            "top_factors":      self.top_factors,
            "weak_factors":     self.weak_factors,
            "verdict":          self.verdict,
        }


def _predict_engagement(score: float) -> tuple[int, int, int, int]:
    """Map virality score to predicted engagement metrics."""
    # Exponential scale — small score difference = large reach difference
    base_views = int(math.exp(score / 15) * 100)
    likes       = int(base_views * 0.06)
    shares      = int(base_views * 0.012)
    saves       = int(base_views * 0.018)
    return base_views, likes, shares, saves


def _verdict(score: float) -> str:
    if score >= 72: return "🔥 High virality"
    if score >= 50: return "📈 Medium virality"
    return "📉 Low virality"


def predict(script: dict, model=None) -> ViralityResult:
    """
    script: GeneratedContent.to_dict()
    model:  XGBRegressor (loaded automatically if None)
    """
    if model is None:
        model = load_model()

    features = extract_features(script)
    X        = features.to_array().reshape(1, -1)
    raw_score = float(model.predict(X)[0])
    score     = round(float(np.clip(raw_score, 0, 100)), 1)

    # Feature importance from model
    importances = model.feature_importances_
    feat_names  = ViralityFeatures.feature_names()
    feat_values = features.to_array()

    factor_list = sorted(
        [
            {
                "feature": name,
                "importance": round(float(imp), 4),
                "value":      round(float(val), 3),
                "impact":     round(float(imp * val * 100), 2),
            }
            for name, imp, val in zip(feat_names, importances, feat_values)
        ],
        key=lambda x: x["impact"],
        reverse=True,
    )

    views, likes, shares, saves = _predict_engagement(score)

    return ViralityResult(
        trend_phrase     = script.get("trend_phrase", script.get("phrase", "")),
        virality_score   = score,
        predicted_views  = views,
        predicted_likes  = likes,
        predicted_shares = shares,
        predicted_saves  = saves,
        top_factors      = factor_list[:5],
        weak_factors     = factor_list[-3:],
        verdict          = _verdict(score),
    )


def score_all_scripts(scripts: list[dict]) -> list[ViralityResult]:
    model = load_model()
    results = []
    for s in scripts:
        r = predict(s, model=model)
        results.append(r)
        print(f"  [{r.virality_score:5.1f}] {r.trend_phrase.title():<40} {r.verdict}")
    return results


# ---------------------------------------------------------------------------
# Pretty printer
# ---------------------------------------------------------------------------
def print_results(results: list[ViralityResult]) -> None:
    for r in results:
        sep = "=" * 70
        print(f"\n{sep}")
        print(f"  {r.trend_phrase.title()}")
        print(f"  Virality Score: {r.virality_score:.1f} / 100   {r.verdict}")
        print(sep)
        print(f"  Predicted reach:")
        print(f"    Views:  {r.predicted_views:,}")
        print(f"    Likes:  {r.predicted_likes:,}")
        print(f"    Shares: {r.predicted_shares:,}")
        print(f"    Saves:  {r.predicted_saves:,}")
        print(f"\n  Top factors driving score:")
        for f in r.top_factors:
            bar = "█" * int(f["impact"] / 2)
            print(f"    {f['feature']:<25} {bar:<20} {f['impact']:5.1f}")
        print(f"\n  Weakest factors (improve these):")
        for f in r.weak_factors:
            print(f"    ✗ {f['feature']:<25} value={f['value']:.2f}")


# ---------------------------------------------------------------------------
# Run directly
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    # Retrain flag
    if "--retrain" in sys.argv or not os.path.exists(MODEL_PATH):
        train_model()

    model = load_model()

    # Load from scripts_output.json if available
    scripts_file = "scripts_output.json"
    if os.path.exists(scripts_file):
        with open(scripts_file) as f:
            scripts = json.load(f)
        print(f"[ViralityModel] Scoring {len(scripts)} scripts from {scripts_file}")
    else:
        print("[ViralityModel] No scripts_output.json — using test stub")
        scripts = [
            {
                "trend_phrase": "ai agents",
                "trend_score":  87.4,
                "niche":        "artificial intelligence",
                "urgency":      "breaking",
                "content_angle": "Show exactly what an AI agent can do that a chatbot cannot.",
                "reel_script": {
                    "hook":     "AI agents just made 90% of SaaS tools obsolete. Here's why.",
                    "story":    "Last week OpenAI's Operator agent completed a full insurance claim without human input. That's not a demo — it's production. Agents don't just answer questions, they take actions: browse, click, fill forms, send emails. The shift from chatbot to agent is as big as mobile was to desktop.",
                    "insights": [
                        "Agents act autonomously — chatbots only respond",
                        "OpenAI Operator handled real insurance claims this week",
                        "By 2026 every enterprise workflow will have an agent layer",
                    ],
                    "cta": "Follow for daily AI breakdowns you won't find on the news.",
                },
                "instagram": {
                    "caption":  "AI agents just made chatbots look ancient. They don't just talk — they act. What job do you think agents will replace first?",
                    "hashtags": ["#AI", "#AIagents", "#futureofwork", "#OpenAI", "#tech", "#automation", "#startups", "#aitools", "#artificialintelligence", "#machinelearning"],
                },
                "linkedin": {
                    "post":     "The chatbot era is over. AI agents are here — and the difference is enormous. A chatbot answers. An agent acts. This week, OpenAI's Operator completed full insurance claims autonomously. No human in the loop. For founders and operators, this changes your build vs buy calculus completely. What are you building that an agent could do instead?",
                    "hashtags": ["#AI", "#FutureOfWork", "#Startups"],
                },
                "thumbnail": {
                    "title":    "AI Agents Killed Chatbots",
                    "subtitle": "Here's What's Next",
                },
            }
        ]

    print("\n[ViralityModel] Scoring scripts...")
    results = score_all_scripts(scripts)
    print_results(results)

    out_file = "virality_output.json"
    with open(out_file, "w") as f:
        json.dump([r.to_dict() for r in results], f, indent=2)
    print(f"\n[ViralityModel] Saved to {out_file}")