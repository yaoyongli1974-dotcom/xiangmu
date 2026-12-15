"""v0.7.0 database constraints: equipment models + location tree.

PostgreSQL itself must protect the invariants of the master data added for
GAP-060-002 / GAP-060-003 — project-scoped uniqueness, the location-type and
status vocabularies, no self-parent, composite (child, project, tenant)
foreign keys for every new reference, forced RLS and cross-tenant
invisibility — independently of the service layer.
"""

from __future__ import annotations

import uuid

import pytest
from helpers import set_tenant_context
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.integration

NEW_TABLES = (
    "equipment_models",
    "locations",
)


def _project(conn, tenant_id, code):
    return conn.execute(
        text(
            "INSERT INTO projects (tenant_id, code, name, status) "
            "VALUES (:t, :c, :c, 'active') RETURNING id"
        ),
        {"t": tenant_id, "c": code},
    ).scalar_one()


def _model(conn, tenant_id, project_id, code, **extra):
    cols = "tenant_id, project_id, code, name"
    vals = ":t, :p, :c, :c"
    params = {"t": tenant_id, "p": project_id, "c": code}
    for key, value in extra.items():
        cols += f", {key}"
        vals += f", :{key}"
        params[key] = value
    return conn.execute(
        text(f"INSERT INTO equipment_models ({cols}) VALUES ({vals}) RETURNING id"),
        params,
    ).scalar_one()


def _location(conn, tenant_id, project_id, code, **extra):
    cols = "tenant_id, project_id, code, name, path"
    vals = ":t, :p, :c, :c, :path"
    params = {"t": tenant_id, "p": project_id, "c": code, "path": extra.pop("path", code)}
    for key, value in extra.items():
        cols += f", {key}"
        vals += f", :{key}"
        params[key] = value
    return conn.execute(
        text(f"INSERT INTO locations ({cols}) VALUES ({vals}) RETURNING id"),
        params,
    ).scalar_one()


def _equipment(conn, tenant_id, project_id, code):
    return conn.execute(
        text(
            "INSERT INTO equipment (tenant_id, project_id, code, name) "
            "VALUES (:t, :p, :c, :c) RETURNING id"
        ),
        {"t": tenant_id, "p": project_id, "c": code},
    ).scalar_one()


def _point(conn, tenant_id, project_id, code):
    return conn.execute(
        text(
            "INSERT INTO location_points (tenant_id, project_id, code, name) "
            "VALUES (:t, :p, :c, :c) RETURNING id"
        ),
        {"t": tenant_id, "p": project_id, "c": code},
    ).scalar_one()


def test_equipment_model_code_unique_per_project(runtime_engine, tenant_a):
    tid = tenant_a["tenant_id"]
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid)
        pid = _project(conn, tid, "MD-U-P")
        _model(conn, tid, pid, "MD-1")

    # same code, same project -> rejected
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            _model(conn, tid, pid, "MD-1")

    # same code, different project -> allowed (master data is project-scoped)
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid)
        other = _project(conn, tid, "MD-U-P2")
        assert _model(conn, tid, other, "MD-1") is not None

    # status vocabulary is enforced by CHECK
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            _model(conn, tid, pid, "MD-2", status="deprecated")


def test_location_tree_checks_and_uniques(runtime_engine, tenant_a):
    tid = tenant_a["tenant_id"]
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid)
        pid = _project(conn, tid, "LOC-U-P")
        root = _location(conn, tid, pid, "B1", location_type="building")

    # duplicate code / path in the same project -> rejected
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            _location(conn, tid, pid, "B1", location_type="building")
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            _location(conn, tid, pid, "B1-DUP", path="B1")

    # location_type vocabulary is enforced by CHECK
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            _location(conn, tid, pid, "X1", location_type="spaceship")

    # a node may not be its own parent
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            conn.execute(
                text(
                    "UPDATE locations SET parent_id = id WHERE id = :i"
                ),
                {"i": root},
            )


def test_master_data_links_rejected_across_projects(
    runtime_engine, tenant_a
):
    """Every new reference is a composite (child, project, tenant) FK."""
    tid = tenant_a["tenant_id"]
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid)
        pid_a = _project(conn, tid, "LK-A")
        pid_b = _project(conn, tid, "LK-B")
        foreign_model = _model(conn, tid, pid_b, "LK-MD-B")
        foreign_location = _location(conn, tid, pid_b, "LK-LOC-B")

    # equipment in A referencing a model of B
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            eq = _equipment(conn, tid, pid_a, "LK-EQ")
            conn.execute(
                text("UPDATE equipment SET model_id = :m WHERE id = :i"),
                {"m": foreign_model, "i": eq},
            )

    # a point in A referencing a location of B
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            pt = _point(conn, tid, pid_a, "LK-PT")
            conn.execute(
                text("UPDATE location_points SET location_id = :l WHERE id = :i"),
                {"l": foreign_location, "i": pt},
            )

    # a location in A whose parent lives in B
    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            _location(
                conn, tid, pid_a, "LK-CHILD", path="LK-CHILD",
                parent_id=foreign_location,
            )


def test_master_data_links_rejected_across_tenants(
    runtime_engine, tenant_a, admin_engine, tenant_b
):
    """tenant_id is part of every composite FK, not just RLS."""
    tid_a = tenant_a["tenant_id"]
    tid_b = tenant_b["tenant_id"]
    with admin_engine.begin() as conn:
        # set up the foreign tenant's master data without RLS interference
        project_b = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'XT-B', 'XT-B', 'active') RETURNING id"
            ),
            {"t": tid_b},
        ).scalar_one()
        model_b = conn.execute(
            text(
                "INSERT INTO equipment_models (tenant_id, project_id, code, name) "
                "VALUES (:t, :p, 'XT-MD', 'XT-MD') RETURNING id"
            ),
            {"t": tid_b, "p": project_b},
        ).scalar_one()
        project_a = conn.execute(
            text(
                "INSERT INTO projects (tenant_id, code, name, status) "
                "VALUES (:t, 'XT-A', 'XT-A', 'active') RETURNING id"
            ),
            {"t": tid_a},
        ).scalar_one()

    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid_a)
            eq = _equipment(conn, tid_a, project_a, "XT-EQ")
            conn.execute(
                text("UPDATE equipment SET model_id = :m WHERE id = :i"),
                {"m": model_b, "i": eq},
            )

    # and the foreign tenant's row is invisible under tenant A's RLS context
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid_a)
        seen = conn.execute(
            text("SELECT count(*) FROM equipment_models WHERE id = :i"),
            {"i": model_b},
        ).scalar_one()
        assert seen == 0


def test_referenced_master_data_cannot_be_hard_deleted(
    runtime_engine, tenant_a
):
    """A live equipment row keeps its model row alive (NO ACTION FK)."""
    tid = tenant_a["tenant_id"]
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid)
        pid = _project(conn, tid, "DEL-P")
        model_id = _model(conn, tid, pid, "DEL-MD")
        eq = _equipment(conn, tid, pid, "DEL-EQ")
        conn.execute(
            text("UPDATE equipment SET model_id = :m WHERE id = :i"),
            {"m": model_id, "i": eq},
        )

    with pytest.raises((IntegrityError, DBAPIError)):
        with runtime_engine.begin() as conn:
            set_tenant_context(conn, tid)
            conn.execute(
                text("DELETE FROM equipment_models WHERE id = :i"),
                {"i": model_id},
            )

    # soft delete (what the service does) keeps the row and the link intact
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid)
        conn.execute(
            text("UPDATE equipment_models SET deleted_at = now() WHERE id = :i"),
            {"i": model_id},
        )
        still_linked = conn.execute(
            text("SELECT model_id FROM equipment WHERE id = :i"), {"i": eq}
        ).scalar_one()
        assert still_linked == model_id


def test_master_data_tables_have_forced_rls(admin_engine, tenant_a):
    with admin_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relname = ANY(:tables)"
            ),
            {"tables": list(NEW_TABLES)},
        ).all()
        assert len(rows) == len(NEW_TABLES)
        for name, rls, force in rows:
            assert rls, f"{name} must ENABLE row level security"
            assert force, f"{name} must FORCE row level security"
        policies = conn.execute(
            text(
                "SELECT count(*) FROM pg_policies "
                "WHERE tablename = ANY(:tables) AND policyname LIKE 'p\\_%\\_tenant\\_isolation'"
            ),
            {"tables": list(NEW_TABLES)},
        ).scalar_one()
        assert policies == len(NEW_TABLES)


def test_location_subtree_paths_are_unique_per_project(runtime_engine, tenant_a):
    """Materialised paths stay unique so prefix subtree queries are exact."""
    tid = tenant_a["tenant_id"]
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid)
        pid = _project(conn, tid, "PATH-P")
        building = _location(conn, tid, pid, "B-A", location_type="building")
        _location(
            conn, tid, pid, "F-1", location_type="floor",
            path="B-A/F-1", parent_id=building,
        )
        _location(
            conn, tid, pid, "R-101", location_type="room",
            path="B-A/F-1/R-101",
        )
        # a descendant of the same path prefix is a distinct path
        paths = conn.execute(
            text("SELECT path FROM locations WHERE project_id = :p ORDER BY path"),
            {"p": pid},
        ).scalars().all()
        assert paths == ["B-A", "B-A/F-1", "B-A/F-1/R-101"]
        assert len(set(paths)) == len(paths)


def test_new_master_data_ids_are_uuids_and_defaults_apply(
    runtime_engine, tenant_a
):
    tid = tenant_a["tenant_id"]
    with runtime_engine.begin() as conn:
        set_tenant_context(conn, tid)
        pid = _project(conn, tid, "DEF-P")
        model_id = _model(conn, tid, pid, "DEF-MD")
        location_id = _location(conn, tid, pid, "DEF-LOC")
        model = conn.execute(
            text(
                "SELECT status, category, deleted_at FROM equipment_models "
                "WHERE id = :i"
            ),
            {"i": model_id},
        ).one()
        assert model[0] == "active" and model[1] == "equipment" and model[2] is None
        location = conn.execute(
            text(
                "SELECT status, location_type, sort_no, deleted_at FROM locations "
                "WHERE id = :i"
            ),
            {"i": location_id},
        ).one()
        assert location[0] == "active" and location[1] == "room"
        assert location[2] == 0 and location[3] is None
        assert isinstance(model_id, uuid.UUID) and isinstance(location_id, uuid.UUID)
