CREATE TABLE IF NOT EXISTS household (id integer primary key check(id=1), revision integer not null, body text not null);
CREATE TABLE IF NOT EXISTS journal (
 batch text not null, seq integer not null, source text not null, day text not null,
 memo text not null, kind text not null, currency text not null,
 cash bigint not null, contra bigint not null, external_id text not null,
 check (cash + contra = 0), primary key(batch,seq));
CREATE INDEX IF NOT EXISTS periods on journal(day,kind);
CREATE INDEX IF NOT EXISTS matches on journal(source,external_id);
CREATE TABLE IF NOT EXISTS sessions (token text primary key, member text, expires bigint, csrf text);
CREATE TABLE IF NOT EXISTS reversals(original text primary key, correction text unique not null);
