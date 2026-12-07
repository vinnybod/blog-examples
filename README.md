# SQLAlchemy: `with_loader_criteria` drops an outer join's NULL-extended rows

A minimal repro for [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy) 2.1.10, also present on `main` at `99a142150b56` (2.1.11.dev).

A global `with_loader_criteria(Child, ...)`, the recipe the ORM docs give for soft delete and multi-tenancy, should filter which `Child` rows exist. On the nullable side of an outer join it belongs in the join's `ON` clause, as `Select.outerjoin(Parent.children)` already does. When the outer join is built with `outerjoin(Parent, Child)` and passed to `select_from()`:

- **2.1** finds `Child` in the WHERE (the scan added for [#13070](https://github.com/sqlalchemy/sqlalchemy/issues/13070)) and appends the criterion to the **WHERE**. A NULL-extended row can never satisfy it, so the outer join behaves like an inner join. "Parents with no visible child" returns nothing.
- **2.0** applied no criterion to `Child` there at all, so a parent whose only child is hidden was missed.

Neither matches the `Select.outerjoin()` form, which puts the criterion in `ON` on both versions.

## Run it

Needs [uv](https://docs.astral.sh/uv/). Nix users: `nix develop` (or direnv) provides Python and uv.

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

To try SQLAlchemy's `main`: `uv run --no-project --with 'sqlalchemy @ git+https://github.com/sqlalchemy/sqlalchemy@main' python repro.py`.

PASS exits 0 and FAIL exits 1. Anything else (an import or build error) prints an error and exits 2, so a broken setup never reads as a verdict.

## The data

[`repro.py`](repro.py) uses in-memory SQLite and three parents:

| Parent | Children | Has a visible child? |
| --- | --- | --- |
| `has-child` | one, `visible=True` | yes |
| `childless` | none | no |
| `hidden-child` | one, `visible=False` | no |

A `do_orm_execute` hook adds `with_loader_criteria(Child, Child.visible.is_(True))` to every SELECT. Both query forms ask for parents with no visible child, so both should return `['childless', 'hidden-child']`.

## Expected

The criterion for an entity on the nullable side of an outer join goes into that join's `ON` clause, whether the join came from `Select.outerjoin()` or from `outerjoin()` passed to `select_from()`:

```sql
SELECT parent.name FROM parent LEFT OUTER JOIN child ON parent.id = child.parent_id AND child.visible IS 1 WHERE child.id IS NULL
```
