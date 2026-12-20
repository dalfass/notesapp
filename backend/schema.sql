-- Jalankan di Supabase Dashboard > SQL Editor.
-- Aman dijalankan berulang kali (idempotent), termasuk untuk upgrade dari versi lama.

create table if not exists public.notes (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title text not null,
  content text,
  is_pinned boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Upgrade dari versi lama (tabel sudah ada tanpa kolom is_pinned)
alter table public.notes add column if not exists is_pinned boolean not null default false;

create index if not exists notes_user_order_idx
  on public.notes (user_id, is_pinned desc, updated_at desc);

alter table public.notes enable row level security;

drop policy if exists "notes_select_own" on public.notes;
drop policy if exists "notes_insert_own" on public.notes;
drop policy if exists "notes_update_own" on public.notes;
drop policy if exists "notes_delete_own" on public.notes;

create policy "notes_select_own" on public.notes for select using ((select auth.uid()) = user_id);
create policy "notes_insert_own" on public.notes for insert with check ((select auth.uid()) = user_id);
create policy "notes_update_own" on public.notes for update using ((select auth.uid()) = user_id);
create policy "notes_delete_own" on public.notes for delete using ((select auth.uid()) = user_id);

create or replace function public.set_updated_at() returns trigger as $$
begin
  new.updated_at = now();
  return new;
end;
$$ language plpgsql;

drop trigger if exists notes_set_updated_at on public.notes;
create trigger notes_set_updated_at before update on public.notes
for each row execute function public.set_updated_at();
