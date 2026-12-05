-- System-scored Writing and Speaking (2026-11-26, Docs/MOCK_EXAM_REDESIGN.md §3).
--
-- Every module is now scored by the system. Writing and Speaking get a
-- rule-based *estimated* band, calculated on the server when the attempt
-- is finalized (a browser-side band could be faked). Free AI providers can
-- replace the rules later without changing this shape.
--
--   assessment_status 'estimated': estimated_band is a system estimate
--   (Writing/Speaking); 'objective' stays answer-key marking; old Writing/
--   Speaking attempts keep 'not_assessed'.
--   score_details: the per-criterion breakdown behind the band, frozen with
--   it (the attempts immutability trigger covers every column).

alter table public.attempts drop constraint if exists attempts_assessment_status_check;
alter table public.attempts
  add constraint attempts_assessment_status_check
  check (assessment_status in ('objective', 'not_assessed', 'estimated'));

alter table public.attempts add column score_details jsonb;

comment on column public.attempts.assessment_status is
  'objective: answer-key marking (Listening/Reading). estimated: a system-estimated band for Writing/Speaking, with the breakdown in score_details. not_assessed: Writing/Speaking finished before 2026-11-26, no band.';
comment on column public.attempts.score_details is
  'Per-criterion breakdown behind an estimated band (method, criteria bands, caps applied). Null for objective attempts.';
