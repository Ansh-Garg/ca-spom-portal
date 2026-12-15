-- Migration 005: Generalise SPOM Set A/B to full CA Final syllabus hierarchy
-- Approved: 2026-12-15

CREATE TABLE IF NOT EXISTS exams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id INTEGER NOT NULL REFERENCES exams(id),
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    paper_number INTEGER,
    is_published INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_subjects (
    user_id TEXT NOT NULL,
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    is_enrolled INTEGER NOT NULL DEFAULT 1,
    notify_on_launch INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, subject_id)
);

-- Extend chapters, mcqs, attempts, user_preferences
ALTER TABLE chapters ADD COLUMN subject_id INTEGER;
ALTER TABLE mcqs ADD COLUMN subject_id INTEGER;
ALTER TABLE mcqs ADD COLUMN chapter_id INTEGER;
ALTER TABLE mcqs ADD COLUMN source TEXT DEFAULT 'ICAI';
ALTER TABLE mcqs ADD COLUMN attempt TEXT;
ALTER TABLE attempts ADD COLUMN subject_id INTEGER;
ALTER TABLE user_preferences ADD COLUMN preferred_subject_id INTEGER;
ALTER TABLE user_preferences ADD COLUMN target_attempt TEXT;
ALTER TABLE user_preferences ADD COLUMN daily_goal_questions INTEGER DEFAULT 20;
ALTER TABLE user_preferences ADD COLUMN daily_goal_minutes INTEGER DEFAULT 30;

-- Seed CA_FINAL exam + 2 published SPOM subjects + 6 unpublished CA Final papers
INSERT INTO exams (code, name)
VALUES ('CA_FINAL', 'CA Final')
ON CONFLICT (code) DO NOTHING;

INSERT INTO subjects (exam_id, code, name, paper_number, is_published)
SELECT e.id, s.code, s.name, s.paper_number, s.is_published
FROM exams e
JOIN (
    SELECT 'LAW_SPOM' AS code, 'Corporate & Economic Laws (SPOM Set A)' AS name, 101 AS paper_number, 1 AS is_published
    UNION ALL SELECT 'SCPM_SPOM', 'Strategic Cost & Performance Management (SPOM Set B)', 102, 1
    UNION ALL SELECT 'FR', 'Financial Reporting', 1, 0
    UNION ALL SELECT 'AFM', 'Advanced Financial Management', 2, 0
    UNION ALL SELECT 'AUDIT', 'Advanced Auditing, Assurance and Professional Ethics', 3, 0
    UNION ALL SELECT 'DT', 'Direct Tax Laws & International Taxation', 4, 0
    UNION ALL SELECT 'IDT', 'Indirect Tax Laws', 5, 0
    UNION ALL SELECT 'IBS', 'Integrated Business Solutions (Multidisciplinary Case Study)', 6, 0
) s ON 1=1
WHERE e.code = 'CA_FINAL'
ON CONFLICT (code) DO NOTHING;

-- Backfill subject_id and chapter_id from legacy set_name / chapter_code
UPDATE chapters
SET subject_id = (
    SELECT id FROM subjects WHERE code = CASE WHEN UPPER(chapters.set_name) = 'B' THEN 'SCPM_SPOM' ELSE 'LAW_SPOM' END
)
WHERE subject_id IS NULL;

UPDATE mcqs
SET subject_id = (
    SELECT id FROM subjects WHERE code = CASE WHEN UPPER(mcqs.set_name) = 'B' THEN 'SCPM_SPOM' ELSE 'LAW_SPOM' END
)
WHERE subject_id IS NULL;

UPDATE mcqs
SET chapter_id = (
    SELECT c.id FROM chapters c WHERE c.code = mcqs.chapter_code
)
WHERE chapter_id IS NULL;

UPDATE attempts
SET subject_id = (
    SELECT id FROM subjects WHERE code = CASE WHEN UPPER(attempts.set_name) = 'B' THEN 'SCPM_SPOM' ELSE 'LAW_SPOM' END
)
WHERE subject_id IS NULL;

UPDATE user_preferences
SET preferred_subject_id = (
    SELECT id FROM subjects WHERE code = CASE WHEN UPPER(COALESCE(user_preferences.preferred_set, 'A')) = 'B' THEN 'SCPM_SPOM' ELSE 'LAW_SPOM' END
)
WHERE preferred_subject_id IS NULL;

-- Compatibility view exposing legacy set column
CREATE VIEW IF NOT EXISTS mcq_sets_v AS
SELECT m.*,
       CASE s.code WHEN 'SCPM_SPOM' THEN 'B' ELSE 'A' END AS legacy_set
FROM mcqs m
LEFT JOIN subjects s ON s.id = m.subject_id;
