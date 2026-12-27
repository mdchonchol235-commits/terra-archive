# Terra Archive

Independent, self-contained 14-platform automated nature documentary video factory (7 YouTube channels + 7 Facebook pages) exploring **Earth's Hidden Realms**.

## Channels & Pages
- **English (`en`)**: Terra Archive (`@terraarchivehq`)
- **Spanish (`es`)**: Terra Archive Español (`@terraarchivees`)
- **German (`de`)**: Terra Archive Deutsch (`@terraarchivede`)
- **French (`fr`)**: Terra Archive Français (`@terraarchivefr`)
- **Portuguese (`pt`)**: Terra Archive Português (`@terraarchivept`)
- **Japanese (`ja`)**: Terra Archive 日本語 (`@terraarchivejptv`)
- **Korean (`ko`)**: Terra Archive 한국어 (`@terraarchivekr`)

## Key Features
- 100% music-free cinematic nature documentaries (natural ambient SFX + scene-change whoosh, normalized to `-14 LUFS`)
- Gemini model chain: `gemini-3.5-flash-lite` → `gemini-3.5-flash` → `gemini-3.6-flash`
- Auto-DST IANA timezone publish slots (`NATIVE_PUBLISH_SLOTS`)
- Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`, `steps=4`) + Pixabay fallback + procedural plates
- Anti-Repetition Thumbnail Guard (`data/recent_thumbnails.json`) + central safe-zone typography
- YouTube Data API v3 (`ENABLE_YOUTUBE_AUTO_COMMENT = False`) + Facebook Graph API v21.0 (`video_reels`, resumable `videos`, auto first-comment with 48h catch-up & 72h cleanup)
- Serverless 24/7 Telegram `/check` & `/chack` status bot on Cloudflare Workers
- Scheduled exclusively via `cron-job.org` (`workflow_dispatch`, no GitHub `schedule:` triggers)
