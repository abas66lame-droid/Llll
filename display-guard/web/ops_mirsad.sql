-- يشتغل مرة وحدة بـ Supabase مال «برنامج مراقبة أعمال الشركة» (مو خادم مِرصاد) → SQL Editor → Run
-- 1) قائمة المسموح لهم بمِرصاد: تبدي فارغة، يعني محد من الموجودين يدخل
create table if not exists public.mirsad_allow (user_id uuid primary key references auth.users(id) on delete cascade, note text default '', added_at timestamptz default now());
alter table public.mirsad_allow enable row level security;
drop policy if exists mirsad_allow_self on public.mirsad_allow;
create policy mirsad_allow_self on public.mirsad_allow for select to authenticated using (user_id = auth.uid());
-- 2) خزنة خاصة لنسخة مِرصاد (بيها المفاتيح): تنقرا بس لمن اسمه بالقائمة. الرفع من لوحة Supabase (Storage) بس
insert into storage.buckets (id, name, public) values ('mirsad', 'mirsad', false) on conflict (id) do nothing;
drop policy if exists mirsad_read on storage.objects;
create policy mirsad_read on storage.objects for select to authenticated
  using (bucket_id = 'mirsad' and exists (select 1 from public.mirsad_allow a where a.user_id = auth.uid()));
-- 3) إعطاء الصلاحية لشخص (غيّر USERNAME لاسم المستخدم ببرنامج الشركة، وشغّل هذا السطر بس):
-- insert into public.mirsad_allow (user_id, note) select id, 'USERNAME' from auth.users where email = 'restamani1+' || lower('USERNAME') || '@gmail.com';
-- سحب الصلاحية:
-- delete from public.mirsad_allow where note = 'USERNAME';
