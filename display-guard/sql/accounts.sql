-- حسابات مِرصاد: شغّله مرة وحدة في Supabase → SQL Editor. وقبله: Authentication → Sign In / Providers → Email → أطفئ «Confirm email».
create table if not exists public.mirsad_profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text unique not null,
  full_name text not null default '',
  role text not null default 'staff' check (role in ('staff','supervisor','manager','admin')),
  branch text not null default '',
  active boolean not null default true,
  created_at timestamptz not null default now()
);
alter table public.mirsad_profiles enable row level security;

create or replace function public.mirsad_is_admin() returns boolean language sql stable security definer set search_path = public as
$$ select exists(select 1 from mirsad_profiles where id = auth.uid() and role = 'admin' and active) $$;
create or replace function public.mirsad_empty() returns boolean language sql stable security definer set search_path = public as
$$ select not exists(select 1 from mirsad_profiles) $$;

drop policy if exists p_read on public.mirsad_profiles;
drop policy if exists p_ins on public.mirsad_profiles;
drop policy if exists p_upd on public.mirsad_profiles;
drop policy if exists p_del on public.mirsad_profiles;
-- كل موظف مسجّل يشوف الأسماء والأدوار؛ الإضافة والتعديل والحذف للمدير العام بس.
-- أول حساب ينسوّى بالجدول الفارغ يصير مدير عام (admin) تلقائياً.
create policy p_read on public.mirsad_profiles for select to authenticated using (true);
create policy p_ins on public.mirsad_profiles for insert to authenticated
  with check (public.mirsad_is_admin() or (public.mirsad_empty() and id = auth.uid() and role = 'admin'));
create policy p_upd on public.mirsad_profiles for update to authenticated using (public.mirsad_is_admin()) with check (public.mirsad_is_admin());
create policy p_del on public.mirsad_profiles for delete to authenticated using (public.mirsad_is_admin());
