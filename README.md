# SQLAlchemy: `with_loader_criteria` turns an outer join into an inner join

A minimal repro for [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy) 2.1.10. The same bug is on `main` at `99a142150b56` (2.1.11.dev).

## What the repro does

It hides some rows with a global filter, then asks for the rows that have no match.

The filter follows the ORM docs' recipe, [Adding global WHERE / ON criteria](https://docs.sqlalchemy.org/en/21/orm/session_events.html#do-orm-execute-global-criteria). A `do_orm_execute` hook adds `with_loader_criteria(Child, Child.visible.is_(True))` to every SELECT. Applications use this recipe for soft delete and multi-tenancy. Its promise is that a hidden `Child` behaves as if it isn't in the table.

The query asks for the parents that have no visible child. The usual SQL for that is an anti-join: left outer join `parent` to `child`, then keep the rows where `child.id IS NULL`.

[`repro.py`](repro.py) uses in-memory SQLite and three parents:

| Parent | Children | Has a visible child? |
| --- | --- | --- |
| `has-child` | one, `visible=True` | yes |
| `childless` | none | no |
| `hidden-child` | one, `visible=False` | no |

The right answer is `['childless', 'hidden-child']`.

## Why it's a bug

SQLAlchemy can build the outer join two ways, and they should give the same SQL:

- `select(...).outerjoin(Parent.children)` puts the filter in the join's `ON` clause. The filter then decides which `Child` rows the join can match, and a parent with no visible child comes out with NULLs. This form returns the right rows on 2.0 and 2.1.
- `select(...).select_from(outerjoin(Parent, Child))` gets the filter in the `WHERE` clause on 2.1. The WHERE runs after the join. A parent with no visible child has NULL in every `child` column, NULL never passes `child.visible IS 1`, and the parent is dropped. The outer join now behaves like an inner join, and the query returns nothing.

The WHERE placement is new in 2.1. It appears to come from the change that applies loader criteria to entities found in the WHERE clause ([#13070](https://github.com/sqlalchemy/sqlalchemy/issues/13070)). On 2.0 the `select_from()` form got no filter at all, so `hidden-child` kept its hidden match and was missed. 2.1 changed a wrong result rather than breaking a right one.

## Run it

You need [uv](https://docs.astral.sh/uv/). With Nix, `nix develop` (or direnv) provides Python and uv.

```console
$ uv run --no-project --with 'sqlalchemy==2.1.10' python repro.py
SQLAlchemy 2.1.10: parents with no visible child
  FAIL select_from(outerjoin(...))  []
       SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id WHERE child.id IS NULL AND child.visible IS 1
  ok   Select.outerjoin(...)        ['childless', 'hidden-child']
       SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 WHERE child.id IS NULL
FAIL: expected ['childless', 'hidden-child'] from every form

$ uv run --no-project --with 'sqlalchemy==2.0.58' python repro.py
SQLAlchemy 2.0.58: parents with no visible child
  FAIL select_from(outerjoin(...))  ['childless']
       SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id WHERE child.id IS NULL
  ok   Select.outerjoin(...)        ['childless', 'hidden-child']
       SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 WHERE child.id IS NULL
FAIL: expected ['childless', 'hidden-child'] from every form
```

To run against SQLAlchemy's `main`:

```console
$ uv run --no-project --with 'sqlalchemy @ git+https://github.com/sqlalchemy/sqlalchemy@main' python repro.py
```

The script exits 0 on PASS and 1 on FAIL. Any other failure, such as an import or build error, prints the error and exits 2, so a broken setup never reads as a verdict.

## Expected

Both forms put the filter in the outer join's `ON` clause:

```sql
SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 WHERE child.id IS NULL
```
