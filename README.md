# SQLAlchemy: `with_loader_criteria` goes in WHERE, not ON, for `outerjoin()` passed to `select_from()`

A minimal repro for [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy) 2.0.58 and 2.1.10. `main` at `99a142150b56` (2.1.11.dev) behaves like 2.1.10.

## What the repro does

It hides some rows with a global filter, then outer-joins to the table that holds them.

The filter follows the ORM docs' recipe, [Adding global WHERE / ON criteria](https://docs.sqlalchemy.org/en/21/orm/session_events.html#do-orm-execute-global-criteria). A `do_orm_execute` hook adds `with_loader_criteria(Child, Child.visible.is_(True))` to every SELECT. Applications use this recipe for soft delete and multi-tenancy. The intent is that a hidden `Child` behaves as if it isn't in the table.

[`repro.py`](repro.py) uses in-memory SQLite and three parents:

| Parent | Children | Has a visible child? |
| --- | --- | --- |
| `has-child` | one, `visible=True` | yes |
| `childless` | none | no |
| `hidden-child` | one, `visible=False` | no |

It runs two queries, each written two ways:

- **columns:** every parent, with its visible child's id or NULL. Expected: all three parents.
- **anti-join:** the parents with no visible child, which keeps the outer-join rows where `child.id IS NULL`. Expected: `childless` and `hidden-child`.

Each query is written once with `select(...).outerjoin(Parent.children)` and once with `select(...).select_from(outerjoin(Parent, Child))`. Both forms describe the same left outer join.

## What goes wrong

`Select.outerjoin()` puts the filter in the join's `ON` clause. ON decides which `Child` rows the join can match, so a parent with no visible child still comes out, with NULLs in the `child` columns. This form returns the expected rows on both versions.

`select_from(outerjoin(...))` puts the filter in the `WHERE` clause instead. WHERE runs after the join. A parent with no visible child has NULL in every `child` column, NULL never passes `child.visible IS 1`, so the parent is dropped. The outer join returns what an inner join would.

When that happens depends on the version:

| Query | 2.0.58 | 2.1.10 |
| --- | --- | --- |
| columns (`Child` in the SELECT list) | filter in WHERE: `has-child` only | filter in WHERE: `has-child` only |
| anti-join (`Child` only in WHERE) | no filter on `Child`: `childless` only | filter in WHERE: no rows |

The 2.1 change to the anti-join appears to come from [#13070](https://github.com/sqlalchemy/sqlalchemy/issues/13070), which applies loader criteria to entities found in the WHERE clause so that `has()` and `any()` are filtered.

## Run it

You need [uv](https://docs.astral.sh/uv/). With Nix, `nix develop` (or direnv) provides Python and uv.

```console
$ uv run --no-project --with 'sqlalchemy==2.1.10' python repro.py
SQLAlchemy 2.1.10
columns: expected [('has-child', 1), ('childless', None), ('hidden-child', None)]
  FAIL select_from(outerjoin(...))  [('has-child', 1)]
       SELECT parent.name, child.id FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id WHERE child.visible IS 1 ORDER BY parent.id
  ok   Select.outerjoin(...)        [('has-child', 1), ('childless', None), ('hidden-child', None)]
       SELECT parent.name, child.id FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 ORDER BY parent.id
anti-join: expected [('childless',), ('hidden-child',)]
  FAIL select_from(outerjoin(...))  []
       SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id WHERE child.id IS NULL AND child.visible IS 1 ORDER BY parent.id
  ok   Select.outerjoin(...)        [('childless',), ('hidden-child',)]
       SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 WHERE child.id IS NULL ORDER BY parent.id
FAIL

$ uv run --no-project --with 'sqlalchemy==2.0.58' python repro.py
SQLAlchemy 2.0.58
columns: expected [('has-child', 1), ('childless', None), ('hidden-child', None)]
  FAIL select_from(outerjoin(...))  [('has-child', 1)]
       SELECT parent.name, child.id FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id WHERE child.visible IS 1 ORDER BY parent.id
  ok   Select.outerjoin(...)        [('has-child', 1), ('childless', None), ('hidden-child', None)]
       SELECT parent.name, child.id FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 ORDER BY parent.id
anti-join: expected [('childless',), ('hidden-child',)]
  FAIL select_from(outerjoin(...))  [('childless',)]
       SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id WHERE child.id IS NULL ORDER BY parent.id
  ok   Select.outerjoin(...)        [('childless',), ('hidden-child',)]
       SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 WHERE child.id IS NULL ORDER BY parent.id
FAIL
```

The SQL shown is what the database received, recorded with a `before_cursor_execute` hook.

To run against SQLAlchemy's `main`:

```console
$ uv run --no-project --with 'sqlalchemy @ git+https://github.com/sqlalchemy/sqlalchemy@main' python repro.py
```

The script exits 0 on PASS and 1 on FAIL. Any other failure, such as an import or build error, prints the error and exits 2, so a broken setup never reads as a verdict.

## Expected

Both forms put the filter in the outer join's `ON` clause, as `Select.outerjoin()` already does:

```sql
SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 WHERE child.id IS NULL
```
