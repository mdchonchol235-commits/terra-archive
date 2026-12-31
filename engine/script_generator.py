"""Script & metadata generator using Gemini model chain with chapter expansion & batched localization."""
from __future__ import annotations

import json
import random
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import requests

from engine.analytics_feedback import pick_hook_style, pick_weighted_realm
from engine.config import GEMINI_API_KEY, GEMINI_MODELS, VIDEO_SPECS, get_channel
from engine.db import get_recent_topic_keys, record_topic

REALMS = ["deep_sea", "jungle", "wildlife", "flora"]

CURATED_TOPIC_SEEDS: Dict[str, List[Tuple[str, str]]] = {
    "deep_sea": [
        ("mariana_trench_hadal_life", "The Creatures Surviving 11,000 Meters Inside the Mariana Trench"),
        ("bioluminescent_abyss_language", "How Deep-Sea Creatures Communicate With Living Light"),
        ("hydrothermal_vents_alien_ecosystems", "Black Smokers: Alien Ecosystems Living Without Sunlight"),
        ("barreleye_fish_transparent_head", "The Barreleye Fish With a Transparent Liquid-Filled Skull"),
        ("giant_siphonophore_longest_animal", "The Giant Siphonophore: A 45-Meter Colonial Predator in the Abyss"),
        ("midnight_zone_pressure_secrets", "How Abyssal Life Survives 1,000 Atmospheres of Crushing Pressure"),
        ("vampire_squid_detritus_survival", "The Vampire Squid That Thrives in Oxygen-Depleted Darkness"),
        ("brine_pools_underwater_lakes", "Brine Pools: Toxic Underwater Lakes at the Bottom of the Ocean"),
    ],
    "jungle": [
        ("congo_basin_hidden_canopy", "Inside the Unexplored Canopy of the Congo Basin Rainforest"),
        ("amazon_flying_rivers", "The Amazon's Flying Rivers That Shape Entire Continents"),
        ("tepui_lost_world_plateaus", "Tepuis: Isolated Sky Islands Holding Prehistoric Species"),
        ("cloud_forests_mist_ecosystems", "High-Altitude Cloud Forests That Harvest Water From Thin Air"),
        ("borneo_limestone_karst_caves", "The Underground Jungle Inside Borneo's Giant Limestone Caves"),
        ("daintree_oldest_rainforest", "Daintree: Earth's 180-Million-Year-Old Living Rainforest"),
    ],
    "wildlife": [
        ("glass_frog_invisible_body", "How Glass Frogs Turn Nearly Transparent While Sleeping"),
        ("tardigrade_cryptobiosis_survival", "Tardigrades: The Microscopic Survivors of Extreme Worlds"),
        ("axolotl_regeneration_mystery", "The Axolotl's Secret to Regrowing Limbs and Heart Tissue"),
        ("lyrebird_acoustic_mimicry", "The Lyrebird That Replicates Entire Rainforest Soundscapes"),
        ("immortal_jellyfish_reset", "Turritopsis Dohrnii: The Jellyfish That Reverses Its Own Age"),
        ("star_nosed_mole_super_sense", "The Star-Nosed Mole: Nature's Fastest Touch-Based Hunter"),
    ],
    "flora": [
        ("bioluminescent_ghost_fungi", "Glowing Ghost Fungi That Turn Nighttime Forests Electric Green"),
        ("nepenthes_pitcher_traps", "Giant Pitcher Plants That Trap Prey With Slippery Physics"),
        ("pando_ancient_aspen_organism", "Pando: The 80,000-Year-Old Forest That Is One Single Living Tree"),
        ("corpse_flower_heat_trick", "The Corpse Flower That Heats Itself to Mimic Decaying Flesh"),
        ("welwitschia_desert_survivor", "Welwitschia: The 1,500-Year-Old Plant With Only Two Leaves"),
        ("wood_wide_web_mycelium", "The Underground Fungal Network Where Ancient Trees Exchange Signals"),
    ],
}


def _strip_angle_brackets(text: str) -> str:
    return re.sub(r"[<>]", "", text or "").strip()


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


SPAM_HASHTAGS = {
    "shorts",
    "short",
    "youtubeshorts",
    "youtube",
    "reels",
    "reel",
    "facebookreels",
    "fyp",
    "foryou",
    "foryoupage",
    "viral",
    "trending",
    "explore",
    "explorepage",
    "subscribe",
    "follow",
    "like",
    "share",
    "video",
    "videos",
    "newvideo",
    "mustwatch",
    "amazing",
    "wow",
    "cool",
    "interesting",
    "fact",
    "facts",
}

NATIVE_FALLBACK_COMMENTS: Dict[str, str] = {
    "en": "Which hidden detail surprised you the most? Tell us below!",
    "es": "¿Qué detalle oculto te sorprendió más? Cuéntanos abajo.",
    "de": "Welches verborgene Detail hat dich am meisten überrascht? Schreib es in die Kommentare!",
    "fr": "Quel détail caché vous a le plus surpris ? Dites-le-nous en commentaire !",
    "pt": "Qual detalhe oculto mais te surpreendeu? Conte aqui nos comentários!",
    "ja": "一番驚いた秘密はどれでしたか？ぜひコメントで教えてください！",
    "ko": "가장 놀라웠던 숨겨진 사실은 무엇인가요? 댓글로 알려주세요!",
}

REGION_STYLE_GUIDE: Dict[str, str] = {
    "en": "United States / global English documentary phrasing",
    "es": "Mexican / neutral Latin American Spanish phrasing",
    "de": "Germany (Hochdeutsch) documentary phrasing",
    "fr": "France metropolitan French documentary phrasing",
    "pt": "Brazilian Portuguese documentary phrasing",
    "ja": "Japan natural documentary Japanese phrasing (NHK/National Geographic tone)",
    "ko": "South Korea natural documentary Korean phrasing",
}

_FILLER_OPENING_RE = re.compile(
    r"^(?:"
    r"welcome(?:\s+back)?\s+to\s+[^.!?]+[.!?]\s*"
    r"|hello(?:\s+everyone|\s+guys|\s+viewers)?[,!.]?\s*"
    r"|hi(?:\s+everyone|\s+there)?[,!.]?\s*"
    r"|hey(?:\s+guys|\s+everyone)?[,!.]?\s*"
    r"|in\s+this\s+(?:video|short|episode|documentary)[,:]?\s*"
    r"|today[,]?\s+we(?:'re|\s+are|\s+will|\s+shall)\s+(?:going\s+to\s+)?(?:explore|look\s+at|dive\s+into|talk\s+about)[^.!?]*[.!?]\s*"
    r"|have\s+you\s+ever\s+wondered\s+"
    r")",
    re.IGNORECASE,
)


def _strip_filler_opening(text: str) -> str:
    """Remove slow greetings or filler intros so the first 2-3s open on the hook."""
    cleaned = (text or "").strip()
    for _ in range(2):
        nxt = _FILLER_OPENING_RE.sub("", cleaned).strip()
        if nxt == cleaned:
            break
        cleaned = nxt
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned or (text or "").strip()


def _is_script_compatible_hashtag(tag_body: str, lang: str) -> bool:
    """Reject obvious foreign-script mismatches (e.g., Hangul in Japanese, Kana in Korean)."""
    if tag_body.lower() == "terraarchive":
        return True
    has_kana = bool(re.search(r"[\u3040-\u30ff]", tag_body))
    has_hangul = bool(re.search(r"[\uac00-\ud7af\u1100-\u11ff]", tag_body))
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", tag_body))
    if lang == "ja":
        return not has_hangul
    if lang == "ko":
        return not has_kana
    # For Latin-script languages (en, es, de, fr, pt), reject CJK/Kana/Hangul hashtags
    return not (has_kana or has_hangul or has_cjk)


def _dedupe_hashtags(tags: List[str], limit: int = 5, lang: str = "en") -> List[str]:
    """Deduplicate hashtags accent-insensitively, strip spam/platform tags, and block foreign-script tags."""
    seen = set()
    result: List[str] = []
    for raw in tags:
        t = str(raw).strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + t.lstrip("#")
        t = re.sub(r"\s+", "", t)
        t = re.sub(r"[<>]", "", t)
        body = t.lstrip("#")
        norm = _strip_accents(body)
        if not norm or len(norm) < 2 or norm in SPAM_HASHTAGS:
            continue
        if not _is_script_compatible_hashtag(body, lang):
            continue
        if norm in seen:
            continue
        seen.add(norm)
        result.append(t)
        if len(result) >= limit:
            break
    return result


def sanitize_youtube_metadata(
    title: str, description: str, tags: List[str]
) -> Tuple[str, str, List[str]]:
    clean_title = _strip_angle_brackets(title)[:100].strip()
    clean_desc = _strip_angle_brackets(description)[:4900].strip()
    clean_tags: List[str] = []
    total_len = 0
    for raw in tags:
        t = _strip_angle_brackets(str(raw).replace("#", "")).strip()
        if not t:
            continue
        add_len = len(t) + (1 if clean_tags else 0)
        if len(clean_tags) >= 20 or total_len + add_len > 495:
            break
        clean_tags.append(t)
        total_len += add_len
    return clean_title, clean_desc, clean_tags


def format_facebook_caption(title: str, paragraph: str, hashtags: List[str], lang: str) -> str:
    """Strictly 3 parts: 1-line title (no #) + 2-3 line paragraph + 3-5 relevant native hashtags at bottom."""
    ch = get_channel(lang)
    line_title = _strip_angle_brackets(title).replace("#", "").replace("\n", " ").strip()[:120]
    para = _strip_angle_brackets(paragraph).replace("#", "").strip()
    para_lines = [ln.strip() for ln in para.splitlines() if ln.strip()]
    para_clean = " ".join(para_lines)[:420]
    merged_tags = _dedupe_hashtags(list(hashtags) + ch.get("default_hashtags", []), limit=5, lang=lang)
    if len(merged_tags) < 3:
        merged_tags = _dedupe_hashtags(merged_tags + ch.get("default_hashtags", []) + ["#TerraArchive"], limit=5, lang=lang)
    return f"{line_title}\n\n{para_clean}\n\n{' '.join(merged_tags)}"


def _call_gemini(prompt: str, json_mode: bool = True, max_output_tokens: int = 8192) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is missing")
    last_err: Optional[Exception] = None
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        gen_cfg: Dict[str, Any] = {
            "temperature": 0.7,
            "maxOutputTokens": max_output_tokens,
        }
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }
        for attempt in range(3):
            try:
                resp = requests.post(url, json=payload, timeout=90)
                if resp.status_code in (429, 503):
                    wait_s = 3.0 * (2 ** attempt)
                    print(f"[gemini] {model} HTTP {resp.status_code} (RESOURCE_EXHAUSTED/busy), backing off {wait_s:.1f}s (attempt {attempt + 1}/3)")
                    time.sleep(wait_s)
                    continue
                resp.raise_for_status()
                data = resp.json()
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                if text:
                    return text
            except Exception as exc:
                last_err = exc
                print(f"[gemini] {model} attempt {attempt + 1}/3 failed: {exc}")
                time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"All Gemini models failed: {last_err}")


def _parse_json_safe(raw: str) -> Any:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def choose_topic(video_type: str, forced_topic: Optional[str] = None) -> Dict[str, str]:
    recent = set(get_recent_topic_keys(days=30))
    if forced_topic:
        slug = re.sub(r"[^a-z0-9]+", "_", forced_topic.lower()).strip("_")[:60]
        return {"topic_key": slug, "topic_title": forced_topic.strip(), "realm": "deep_sea"}

    # Winner-biased realm selection with exploration floor & 30-day dedup cooldown
    preferred_realm = pick_weighted_realm(list(recent))
    preferred_hook = pick_hook_style()
    realm_order = [preferred_realm] + [r for r in REALMS if r != preferred_realm]
    for realm in realm_order:
        candidates = [(k, t) for k, t in CURATED_TOPIC_SEEDS[realm] if k not in recent]
        if candidates:
            k, t = random.choice(candidates)
            return {"topic_key": k, "topic_title": t, "realm": realm, "hook_style": preferred_hook}

    # Ask Gemini for a fresh science-backed Earth's Hidden Realms topic
    realm = preferred_realm
    avoid_list = ", ".join(list(recent)[:30])
    prompt = (
        f"Generate ONE fresh, scientifically accurate documentary topic for 'Terra Archive' "
        f"about the realm '{realm}' (deep_sea=Mariana Trench/bioluminescence, jungle=Amazon/Congo, "
        f"wildlife=rare bizarre animals, flora=ancient trees/carnivorous plants/glowing fungi). "
        f"Format: {video_type}. Avoid these already used slugs: {avoid_list}. "
        f"Return JSON: {{\"topic_key\": \"snake_case_slug\", \"topic_title\": \"Compelling English title\", \"realm\": \"{realm}\"}}"
    )
    try:
        data = _parse_json_safe(_call_gemini(prompt, json_mode=True, max_output_tokens=512))
        tk = re.sub(r"[^a-z0-9_]+", "_", str(data.get("topic_key", "")).lower()).strip("_")[:60]
        tt = str(data.get("topic_title", "")).strip()
        if tk and tt:
            return {"topic_key": tk, "topic_title": tt, "realm": str(data.get("realm", realm))}
    except Exception as exc:
        print(f"[script] Gemini topic fallback: {exc}")

    # Last-resort pick
    k, t = random.choice(CURATED_TOPIC_SEEDS[realm])
    unique_key = f"{k}_{int(time.time()) % 10000}"
    return {"topic_key": unique_key, "topic_title": t, "realm": realm}


def _count_words(text: str) -> int:
    return len([w for w in re.split(r"\s+", (text or "").strip()) if w])


def _expand_chapter(topic_title: str, realm: str, chapter_title: str, target_words: int, video_type: str) -> str:
    prompt = (
        f"You are writing a cinematic, 100% science-backed nature documentary script for 'Terra Archive' "
        f"(format: {video_type}, realm: {realm}).\n"
        f"Episode: {topic_title}\n"
        f"Write ONLY the spoken narration for the chapter titled: '{chapter_title}'.\n"
        f"Length: approximately {target_words} words. Rich sensory storytelling, real scientific facts, "
        f"species names, depths/locations, dramatic pacing. No stage directions, no markdown headings, no brackets. "
        f"Return plain narration prose."
    )
    return _call_gemini(prompt, json_mode=False, max_output_tokens=4096).strip()


def generate_master_script(topic: Dict[str, str], video_type: str) -> Dict[str, Any]:
    spec = VIDEO_SPECS[video_type]
    min_words, max_words = spec["word_range"]
    min_scenes, max_scenes = spec["scene_range"]
    target_scenes = (min_scenes + max_scenes) // 2

    if video_type == "short":
        prompt = (
            f"Create a cinematic, science-backed YouTube Short / Facebook Reel documentary script for 'Terra Archive'.\n"
            f"Topic: {topic['topic_title']} (Realm: {topic['realm']})\n"
            f"Rules:\n"
            f"- Strict spoken word count: {min_words} to {max_words} words total (target ~55 seconds).\n"
            f"- Exactly {target_scenes} visual scenes.\n"
            f"- FIRST 2-3 SECONDS HOOK (Scene 0): Open IMMEDIATELY with a sharp curiosity gap, startling visual contrast, "
            f"or concrete scientific claim (under 14 words). NO greetings, NO 'Welcome to', NO 'In this video', NO 'Today we', NO filler intros.\n"
            f"- Real scientific facts, zero myths, zero background music cues.\n"
            f"- Thumbnail prompt MUST specify: ONE bold focal subject centered or rule-of-thirds, dramatic rim lighting, "
            f"strong figure-ground separation, deep blurred dark background, minimal clutter, mobile-legible contrast, NO text/watermarks/logos.\n"
            f"- Hashtags: 3-5 topic-specific hashtags ONLY (no #fyp, #viral, #trending, #shorts, #reels).\n"
            f"Return valid JSON:\n"
            f"{{\n"
            f'  "hook_banner": "2-4 word ultra-concise hook (max 28 chars)",\n'
            f'  "era_badge": "SHORT REALM/DEPTH BADGE (max 16 chars, e.g. 10,900M ABYSS)",\n'
            f'  "thumbnail_headline": "2-4 WORD PUNCHY HEADLINE",\n'
            f'  "thumbnail_prompt": "Ultra-photorealistic cinematic close-up of ONE bold focal subject, strong figure-ground separation, dramatic rim lighting, shallow depth of field, dark moody background, no text, no watermark, no logos",\n'
            f'  "sfx_mood": "ocean|rain|wind|space",\n'
            f'  "title": "Curiosity-driven English title under 75 chars (no clickbait lies)",\n'
            f'  "description": "Concise 2-3 sentence documentary description with natural search keywords",\n'
            f'  "fb_paragraph": "Compelling 2-3 line summary paragraph without hashtags",\n'
            f'  "tags": ["10-15 SEO tags without #"],\n'
            f'  "hashtags": ["3-5 unique topic-relevant hashtags"],\n'
            f'  "first_comment": "Engaging viewer question without any URL",\n'
            f'  "scenes": [\n'
            f'    {{"narration": "one crisp sentence", "visual_prompt": "photorealistic cinematic scene prompt, no text, no logo"}}\n'
            f"  ]\n"
            f"}}"
        )
        data = _parse_json_safe(_call_gemini(prompt, json_mode=True, max_output_tokens=4096))
        scenes = data.get("scenes", [])
        if scenes and isinstance(scenes[0], dict):
            scenes[0]["narration"] = _strip_filler_opening(scenes[0].get("narration", ""))
        full_text = " ".join(s.get("narration", "") for s in scenes)
        data["full_narration"] = full_text
        data["word_count"] = _count_words(full_text)
        data["topic"] = topic
        data["video_type"] = video_type
        return data

    # Medium (8-12m, 1200-1800 words) & Deep-Dive (30-40m, 4500-6000 words)
    chapter_count = 6 if video_type == "medium" else 12
    words_per_chapter = max(200, ((min_words + max_words) // 2) // chapter_count)

    outline_prompt = (
        f"Plan a cinematic, science-backed documentary for 'Terra Archive' ({video_type}, target {min_words}-{max_words} words).\n"
        f"Topic: {topic['topic_title']} (Realm: {topic['realm']})\n"
        f"Rules:\n"
        f"- Chapter 1 must open immediately with a sharp curiosity gap or concrete claim (no greetings/filler).\n"
        f"- Thumbnail prompt MUST emphasize ONE bold focal subject, strong figure-ground separation, dramatic rim lighting, shallow depth of field, zero clutter, NO text/watermarks/logos.\n"
        f"- Hashtags: 3-5 relevant documentary hashtags ONLY (no #fyp, #viral, #trending, #shorts, #reels).\n"
        f"Return valid JSON:\n"
        f"{{\n"
        f'  "hook_banner": "2-4 word ultra-concise hook (max 28 chars)",\n'
        f'  "era_badge": "SHORT REALM/DEPTH BADGE (max 16 chars)",\n'
        f'  "thumbnail_headline": "2-4 WORD PUNCHY HEADLINE",\n'
        f'  "thumbnail_prompt": "Ultra-photorealistic cinematic close-up of ONE bold focal subject, strong figure-ground separation, dramatic rim lighting, deep blurred background, no text, no watermark, no logos",\n'
        f'  "sfx_mood": "ocean|rain|wind|space",\n'
        f'  "title": "Curiosity-driven English title under 80 chars",\n'
        f'  "description": "Rich documentary description with summary",\n'
        f'  "fb_paragraph": "Compelling 2-3 line summary paragraph without hashtags",\n'
        f'  "tags": ["12-16 SEO tags without #"],\n'
        f'  "hashtags": ["3-5 unique topic-relevant hashtags"],\n'
        f'  "first_comment": "Engaging viewer question without any URL",\n'
        f'  "chapters": ["{chapter_count} compelling chapter titles"]\n'
        f"}}"
    )
    meta = _parse_json_safe(_call_gemini(outline_prompt, json_mode=True, max_output_tokens=2048))
    chapters = meta.get("chapters") or [f"Chapter {i+1}: Hidden World" for i in range(chapter_count)]

    narrations: List[str] = []
    for ch_idx, ch_title in enumerate(chapters[:chapter_count]):
        narr = _expand_chapter(topic["topic_title"], topic["realm"], ch_title, words_per_chapter, video_type)
        if ch_idx == 0:
            narr = _strip_filler_opening(narr)
        narrations.append(narr)

    full_text = "\n\n".join(narrations)
    # Auto-expansion guard if word count is still below minimum
    extra_idx = 1
    while _count_words(full_text) < min_words and extra_idx <= 4:
        gap = min_words - _count_words(full_text) + 120
        bonus = _expand_chapter(
            topic["topic_title"],
            topic["realm"],
            f"Deep Discovery {extra_idx}: Unanswered Scientific Mysteries",
            min(gap, 550),
            video_type,
        )
        narrations.append(bonus)
        full_text = "\n\n".join(narrations)
        extra_idx += 1

    # Split into balanced scenes (target_scenes) with visual prompts
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", full_text.replace("\n", " ")) if s.strip()]
    chunk_size = max(1, len(sentences) // target_scenes)
    scenes: List[Dict[str, str]] = []
    for i in range(0, len(sentences), chunk_size):
        chunk = " ".join(sentences[i : i + chunk_size]).strip()
        if chunk:
            scenes.append({"narration": chunk, "visual_prompt": ""})
        if len(scenes) >= max_scenes:
            if i + chunk_size < len(sentences):
                scenes[-1]["narration"] += " " + " ".join(sentences[i + chunk_size :])
            break

    # Populate visual prompts in batches of 12 scenes
    for start in range(0, len(scenes), 12):
        batch = scenes[start : start + 12]
        items_txt = "\n".join(f"{idx+1}. {b['narration'][:220]}" for idx, b in enumerate(batch))
        vp_prompt = (
            f"Generate {len(batch)} distinct, ultra-photorealistic cinematic nature documentary visual prompts "
            f"(no text, no watermark, no logos, no borders) matching these narration segments for '{topic['topic_title']}':\n"
            f"{items_txt}\n"
            f"Return JSON array of {len(batch)} strings."
        )
        try:
            prompts = _parse_json_safe(_call_gemini(vp_prompt, json_mode=True, max_output_tokens=2048))
            if isinstance(prompts, list):
                for idx, p_str in enumerate(prompts[: len(batch)]):
                    scenes[start + idx]["visual_prompt"] = str(p_str).strip()
        except Exception as exc:
            print(f"[script] Visual prompt batch warning: {exc}")
        for idx in range(len(batch)):
            if not scenes[start + idx]["visual_prompt"]:
                scenes[start + idx]["visual_prompt"] = (
                    f"Cinematic photorealistic documentary shot of {topic['topic_title']}, "
                    f"dramatic atmospheric lighting, National Geographic style, no text, no watermark"
                )

    meta["scenes"] = scenes
    meta["full_narration"] = full_text
    meta["word_count"] = _count_words(full_text)
    meta["topic"] = topic
    meta["video_type"] = video_type
    return meta


def localize_script(master: Dict[str, Any], lang: str) -> Dict[str, Any]:
    """Localize script & metadata into the target language (batched 12 scenes at a time)."""
    if lang == "en":
        out = dict(master)
        out["language"] = "en"
        title, desc, tags = sanitize_youtube_metadata(
            out.get("title", master["topic"]["topic_title"]),
            out.get("description", ""),
            out.get("tags", []),
        )
        out["title"] = title
        out["description"] = desc
        out["tags"] = tags
        out["fb_caption"] = format_facebook_caption(title, out.get("fb_paragraph", desc), out.get("hashtags", []), "en")
        out["first_comment"] = re.sub(r"https?://\S+", "", str(out.get("first_comment", ""))).strip()
        return out

    ch = get_channel(lang)
    lang_name = ch["language_name"]
    region_style = REGION_STYLE_GUIDE.get(lang, lang_name)
    meta_prompt = (
        f"Localize the following nature documentary metadata into natural, native {lang_name} ({ch['native_name']}).\n"
        f"Target region phrasing: {region_style}. Brand: {ch['name']}. Keep scientific terms accurate.\n"
        f"Strict rules:\n"
        f"- Title, description, and hashtags must read natively in {lang_name} (NO mismatched foreign words/hashtags).\n"
        f"- Generate 3-5 relevant topic-specific hashtags in {lang_name} ONLY (NO #fyp, #viral, #trending, #shorts, #reels).\n"
        f"- hook_banner: 2-4 concise high-impact words (max 28 chars, or max 14 chars for ja/ko).\n"
        f"- era_badge: ultra-short realm/depth badge (max 16 chars, or max 10 chars for ja/ko).\n"
        f"- thumbnail_headline: 2-4 punchy mobile-legible words in {lang_name}.\n"
        f"- No URLs in first_comment.\n"
        f"Input JSON:\n"
        + json.dumps(
            {
                "hook_banner": master.get("hook_banner", ""),
                "era_badge": master.get("era_badge", ""),
                "thumbnail_headline": master.get("thumbnail_headline", ""),
                "title": master.get("title", ""),
                "description": master.get("description", ""),
                "fb_paragraph": master.get("fb_paragraph", ""),
                "tags": master.get("tags", []),
                "hashtags": master.get("hashtags", []),
                "first_comment": master.get("first_comment", ""),
            },
            ensure_ascii=False,
        )
        + f"\nReturn valid JSON with the exact same keys in {lang_name}."
    )
    localized = _parse_json_safe(_call_gemini(meta_prompt, json_mode=True, max_output_tokens=2048))

    # Batched 12-scene narration localization
    scenes_out: List[Dict[str, str]] = []
    src_scenes = master.get("scenes", [])
    for start in range(0, len(src_scenes), 12):
        batch = src_scenes[start : start + 12]
        texts = [s.get("narration", "") for s in batch]
        sc_prompt = (
            f"Translate and naturally adapt these {len(texts)} documentary narration segments into native {lang_name} "
            f"(voiceover-ready, engaging, concise, preserving scientific accuracy). "
            f"Return a JSON array of EXACTLY {len(texts)} strings:\n"
            + json.dumps(texts, ensure_ascii=False)
        )
        try:
            translated = _parse_json_safe(_call_gemini(sc_prompt, json_mode=True, max_output_tokens=4096))
            if not isinstance(translated, list) or len(translated) != len(batch):
                translated = texts
        except Exception as exc:
            print(f"[localize] Batch {start} fallback for {lang}: {exc}")
            translated = texts
        for idx, s in enumerate(batch):
            scenes_out.append(
                {
                    "narration": str(translated[idx]).strip(),
                    "visual_prompt": s.get("visual_prompt", ""),
                }
            )

    title, desc, tags = sanitize_youtube_metadata(
        str(localized.get("title", master.get("title", ""))),
        str(localized.get("description", master.get("description", ""))),
        list(localized.get("tags", master.get("tags", []))),
    )
    full_narration = " ".join(s["narration"] for s in scenes_out)
    first_comment = re.sub(r"https?://\S+", "", str(localized.get("first_comment", ""))).strip()
    if not first_comment:
        first_comment = NATIVE_FALLBACK_COMMENTS.get(lang, NATIVE_FALLBACK_COMMENTS["en"])

    clean_hashtags = _dedupe_hashtags(
        list(localized.get("hashtags", [])) + ch.get("default_hashtags", []),
        limit=5,
        lang=lang,
    )

    return {
        "language": lang,
        "topic": master["topic"],
        "video_type": master["video_type"],
        "hook_banner": str(localized.get("hook_banner", master.get("hook_banner", ""))).strip(),
        "era_badge": str(localized.get("era_badge", master.get("era_badge", ""))).strip(),
        "thumbnail_headline": str(localized.get("thumbnail_headline", master.get("thumbnail_headline", ""))).strip(),
        "thumbnail_prompt": master.get("thumbnail_prompt", ""),
        "sfx_mood": master.get("sfx_mood", "ocean"),
        "title": title,
        "description": desc,
        "tags": tags,
        "hashtags": clean_hashtags,
        "fb_caption": format_facebook_caption(
            title, str(localized.get("fb_paragraph", desc)), clean_hashtags, lang
        ),
        "first_comment": first_comment,
        "scenes": scenes_out,
        "full_narration": full_narration,
        "word_count": _count_words(full_narration),
    }


def mark_topic_used(topic: Dict[str, str], video_type: str) -> None:
    record_topic(topic["topic_key"], topic["topic_title"], topic["realm"], video_type)
