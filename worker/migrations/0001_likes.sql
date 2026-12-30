CREATE TABLE likes (
  figure_id TEXT NOT NULL,
  voter TEXT NOT NULL,
  created_at INTEGER NOT NULL DEFAULT (unixepoch()),
  PRIMARY KEY (figure_id, voter)
) WITHOUT ROWID;

CREATE INDEX likes_by_voter ON likes(voter);
