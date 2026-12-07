"""SQLAlchemy 2.1: with_loader_criteria drops the NULL-extended rows of an outer join.

Run: uv run --no-project --with 'sqlalchemy==2.1.10' python repro.py
PASS exits 0, FAIL exits 1, anything else (an import error, say) exits 2.
"""

import sys

try:
    import sqlalchemy as sa
    from sqlalchemy import ForeignKey, event, outerjoin, select
    from sqlalchemy.orm import (
        DeclarativeBase,
        Mapped,
        Session,
        mapped_column,
        relationship,
        with_loader_criteria,
    )
except Exception as exc:  # noqa: BLE001
    print(f"error: {exc!r}")
    sys.exit(2)


class Base(DeclarativeBase):
    pass


class Parent(Base):
    __tablename__ = "parent"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    children: Mapped[list["Child"]] = relationship()


class Child(Base):
    __tablename__ = "child"
    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parent.id"))
    visible: Mapped[bool]


# The global-filter recipe from the ORM docs (soft delete, multi-tenancy):
# https://docs.sqlalchemy.org/en/21/orm/session_events.html#do-orm-execute-global-criteria
@event.listens_for(Session, "do_orm_execute")
def _only_visible_children(state):
    if state.is_select:
        state.statement = state.statement.options(
            with_loader_criteria(Child, Child.visible.is_(True))
        )


# Neither of these parents has a visible child.
EXPECTED = ["childless", "hidden-child"]

CHILDLESS = {
    "select_from(outerjoin(...))": select(Parent.name)
    .select_from(outerjoin(Parent, Child))
    .where(Child.id.is_(None)),
    "Select.outerjoin(...)": select(Parent.name)
    .outerjoin(Parent.children)
    .where(Child.id.is_(None)),
}


def main() -> int:
    engine = sa.create_engine("sqlite://", echo=False)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            [
                Parent(id=1, name="has-child", children=[Child(id=1, visible=True)]),
                Parent(id=2, name="childless"),
                Parent(id=3, name="hidden-child", children=[Child(id=2, visible=False)]),
            ]
        )
        session.commit()

    print(f"SQLAlchemy {sa.__version__}: parents with no visible child")
    failed = False
    with Session(engine) as session:
        for label, stmt in CHILDLESS.items():
            rows = session.execute(stmt).scalars().all()
            ok = sorted(rows) == EXPECTED
            failed |= not ok
            print(f"  {'ok  ' if ok else 'FAIL'} {label:28} {rows}")
            compiled = stmt.options(
                with_loader_criteria(Child, Child.visible.is_(True))
            ).compile(engine)
            print("       " + " ".join(str(compiled).split()))
    print(f"FAIL: expected {EXPECTED} from every form" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc!r}")
        sys.exit(2)
