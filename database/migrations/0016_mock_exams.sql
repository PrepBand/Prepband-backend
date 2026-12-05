-- Mock exams as bundles (2026-11-26, Docs/MOCK_EXAM_REDESIGN.md).
--
-- Students now only take full mock exams. A mock exam is a named bundle of
-- four published tests, one per module (Listening, Reading, Writing,
-- Speaking), that admins assemble and publish together. Practice sets and
-- single-section mocks are gone; existing published tests stay and are
-- reused as the modules of mock exams.
--
-- mock_attempts keeps pinning the exact test_version of each module at
-- start, so editing a published mock exam never changes an exam a student
-- is already taking. The new mock_attempts.mock_exam_id records which
-- bundle was taken (null for mocks started before this migration).
--
-- Writes go through the API only (audited). Browsers get no access at all.

create table public.mock_exams (
  id uuid primary key default gen_random_uuid(),
  title text not null check (char_length(title) between 3 and 120),
  status text not null default 'draft' check (status in ('draft', 'published', 'archived')),
  display_order integer not null default 0,
  listening_test_id uuid references public.tests (id) on delete restrict,
  reading_test_id uuid references public.tests (id) on delete restrict,
  writing_test_id uuid references public.tests (id) on delete restrict,
  speaking_test_id uuid references public.tests (id) on delete restrict,
  source text not null default 'manual' check (source in ('manual', 'ai')),
  created_by uuid references auth.users (id) on delete set null,
  published_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),

  -- A published mock exam always has all four modules.
  constraint mock_exams_published_is_complete check (
    status <> 'published'
    or (listening_test_id is not null and reading_test_id is not null
        and writing_test_id is not null and speaking_test_id is not null)
  ),
  constraint mock_exams_published_has_date check (status <> 'published' or published_at is not null)
);

comment on table public.mock_exams is
  'A full mock exam: one published test per module, taken together as Listening -> Reading -> Writing -> Speaking.';

create index mock_exams_status_order_idx on public.mock_exams (status, display_order, created_at);

create or replace function public.touch_mock_exams_updated_at()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

create trigger mock_exams_touch_updated_at
  before update on public.mock_exams
  for each row
  execute function public.touch_mock_exams_updated_at();

revoke execute on function public.touch_mock_exams_updated_at() from public, anon, authenticated;

alter table public.mock_exams enable row level security;
revoke all on public.mock_exams from anon, authenticated;

-- --- which bundle a mock attempt took ---------------------------------------

alter table public.mock_attempts
  add column mock_exam_id uuid references public.mock_exams (id) on delete restrict;

create index mock_attempts_exam_idx on public.mock_attempts (mock_exam_id, student_id);

-- --- starting point: a draft "Mock Exam 1" from the newest published tests ---
-- An admin reviews it on the Mock exams page and publishes it. Empty slots
-- stay empty when a module has no published test yet.

insert into public.mock_exams (title, status, listening_test_id, reading_test_id, writing_test_id, speaking_test_id)
select
  'Mock Exam 1',
  'draft',
  (select id from public.tests where module = 'listening' and status = 'published' and current_version_id is not null order by created_at desc limit 1),
  (select id from public.tests where module = 'reading' and status = 'published' and current_version_id is not null order by created_at desc limit 1),
  (select id from public.tests where module = 'writing' and status = 'published' and current_version_id is not null order by created_at desc limit 1),
  (select id from public.tests where module = 'speaking' and status = 'published' and current_version_id is not null order by created_at desc limit 1);
