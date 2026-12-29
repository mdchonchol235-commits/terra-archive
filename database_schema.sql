-- Terra Archive — 14-Platform Automated Video Factory Schema
-- Independent fresh Supabase database (PostgreSQL)

CREATE TABLE IF NOT EXISTS public.videos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_key TEXT NOT NULL,
    topic_title TEXT NOT NULL,
    realm TEXT NOT NULL DEFAULT 'deep_sea',
    video_type TEXT NOT NULL CHECK (video_type IN ('short', 'medium', 'deep_dive')),
    language TEXT NOT NULL CHECK (language IN ('en', 'es', 'de', 'fr', 'pt', 'ja', 'ko')),
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    tags TEXT[] NOT NULL DEFAULT '{}',
    hashtags TEXT[] NOT NULL DEFAULT '{}',
    script_text TEXT NOT NULL DEFAULT '',
    word_count INTEGER NOT NULL DEFAULT 0,
    duration_sec DOUBLE PRECISION NOT NULL DEFAULT 0,
    batch_slot TEXT NOT NULL DEFAULT 'short_1',
    status TEXT NOT NULL DEFAULT 'rendered',
    youtube_video_id TEXT,
    youtube_url TEXT,
    youtube_publish_at TIMESTAMPTZ,
    facebook_video_id TEXT,
    facebook_url TEXT,
    facebook_publish_at TIMESTAMPTZ,
    facebook_comment_id TEXT,
    facebook_commented_at TIMESTAMPTZ,
    pending_comment_text TEXT NOT NULL DEFAULT '',
    thumbnail_hash TEXT,
    thumbnail_prompt TEXT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_videos_lang_status ON public.videos (language, status);
CREATE INDEX IF NOT EXISTS idx_videos_fb_comment ON public.videos (facebook_video_id, facebook_commented_at)
    WHERE facebook_video_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_videos_topic_key ON public.videos (topic_key);
CREATE INDEX IF NOT EXISTS idx_videos_created_at ON public.videos (created_at DESC);

CREATE TABLE IF NOT EXISTS public.topic_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_key TEXT UNIQUE NOT NULL,
    topic_title TEXT NOT NULL,
    realm TEXT NOT NULL DEFAULT 'deep_sea',
    video_type TEXT NOT NULL,
    used_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_topic_history_used_at ON public.topic_history (used_at DESC);

CREATE TABLE IF NOT EXISTS public.thumbnail_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    bg_hash TEXT NOT NULL,
    prompt TEXT NOT NULL,
    headline TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    video_id UUID REFERENCES public.videos(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_thumbnail_history_created_at ON public.thumbnail_history (created_at DESC);

CREATE TABLE IF NOT EXISTS public.pipeline_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_slot TEXT NOT NULL,
    video_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'started',
    languages_ok INTEGER NOT NULL DEFAULT 0,
    languages_total INTEGER NOT NULL DEFAULT 7,
    summary_text TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_started_at ON public.pipeline_runs (started_at DESC);

-- Auto-update updated_at trigger
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_videos_updated_at ON public.videos;
CREATE TRIGGER trg_videos_updated_at
    BEFORE UPDATE ON public.videos
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- Grants for service_role (and lock down anon/authenticated)
ALTER TABLE public.videos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.topic_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.thumbnail_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pipeline_runs ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO service_role;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO service_role;

DROP POLICY IF EXISTS service_role_all_videos ON public.videos;
CREATE POLICY service_role_all_videos ON public.videos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all_topic_history ON public.topic_history;
CREATE POLICY service_role_all_topic_history ON public.topic_history
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all_thumbnail_history ON public.thumbnail_history;
CREATE POLICY service_role_all_thumbnail_history ON public.thumbnail_history
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all_pipeline_runs ON public.pipeline_runs;
CREATE POLICY service_role_all_pipeline_runs ON public.pipeline_runs
    FOR ALL TO service_role USING (true) WITH CHECK (true);
