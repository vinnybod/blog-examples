"""with_loader_criteria goes in WHERE, not ON, for outerjoin() passed to select_from().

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


# Each case: a query through select_from(outerjoin(...)), the same query
# through Select.outerjoin(), and the rows both should return.
CASES = {
    "columns": (
        select(Parent.name, Child.id)
        .select_from(outerjoin(Parent, Child))
        .order_by(Parent.id),
        select(Parent.name, Child.id).outerjoin(Parent.children).order_by(Parent.id),
        [("has-child", 1), ("childless", None), ("hidden-child", None)],
    ),
    "anti-join": (
        select(Parent.name)
        .select_from(outerjoin(Parent, Child))
        .where(Child.id.is_(None))
        .order_by(Parent.id),
        select(Parent.name)
        .outerjoin(Parent.children)
        .where(Child.id.is_(None))
        .order_by(Parent.id),
        [("childless",), ("hidden-child",)],
    ),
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

    executed: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _record(_conn, _cursor, statement, *_args):
        executed.append(" ".join(statement.split()))

    print(f"SQLAlchemy {sa.__version__}")
    failed = False
    with Session(engine) as session:
        for case, (via_select_from, via_outerjoin, expected) in CASES.items():
            print(f"{case}: expected {expected}")
            for label, stmt in (
                ("select_from(outerjoin(...))", via_select_from),
                ("Select.outerjoin(...)", via_outerjoin),
            ):
                rows = [tuple(row) for row in session.execute(stmt)]
                ok = rows == expected
                failed |= not ok
                print(f"  {'ok  ' if ok else 'FAIL'} {label:28} {rows}")
                print(f"       {executed[-1]}")
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc!r}")
        sys.exit(2)
