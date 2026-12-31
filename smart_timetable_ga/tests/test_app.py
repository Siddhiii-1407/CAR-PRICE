"""Comprehensive test suite for Smart College Timetable Generator (GA)."""

import os
import tempfile
import unittest

from app.genetic_algorithm import (
    ClassroomInfo,
    Gene,
    LectureRequirement,
    TimetableGeneticAlgorithm,
)
from app.main import create_app


class TimetableGATestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.app = create_app(db_path=self.db_path)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def _get_csrf(self) -> str:
        res = self.client.get("/login")
        html = res.get_data(as_text=True)
        marker = 'name="csrf_token" value="'
        start = html.index(marker) + len(marker)
        end = html.index('"', start)
        return html[start:end]

    def _login(self, username: str, password: str) -> str:
        csrf = self._get_csrf()
        res = self.client.post(
            "/login",
            data={"username": username, "password": password, "csrf_token": csrf},
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        return self._get_csrf_from_session()

    def _get_csrf_from_session(self) -> str:
        with self.client.session_transaction() as sess:
            return sess["csrf_token"]

    def test_auth_and_rbac(self) -> None:
        # Unauthenticated API returns 401
        self.assertEqual(self.client.get("/api/admin/stats").status_code, 401)

        # Student cannot access admin stats (403)
        self._login("student1", "student123")
        self.assertEqual(self.client.get("/api/admin/stats").status_code, 403)
        self.client.get("/logout")

        # Faculty cannot access admin stats (403)
        self._login("prof.verma", "faculty123")
        self.assertEqual(self.client.get("/api/admin/stats").status_code, 403)
        self.client.get("/logout")

        # Admin can access admin stats (200)
        self._login("admin", "admin123")
        res = self.client.get("/api/admin/stats")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertGreaterEqual(data["total_faculty"], 5)

    def test_crud_operations(self) -> None:
        csrf = self._login("admin", "admin123")
        res = self.client.post(
            "/api/departments",
            json={"code": "MECH", "name": "Mechanical Engineering"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(res.status_code, 201)
        dept_id = res.get_json()["id"]

        del_res = self.client.delete(
            f"/api/departments/{dept_id}",
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(del_res.status_code, 200)

    def test_ga_conflict_detection(self) -> None:
        reqs = [
            LectureRequirement(1, "CS1", "Sub 1", 1, 1, 50, False),
            LectureRequirement(2, "CS2", "Sub 2", 1, 1, 50, True),
        ]
        rooms = [
            ClassroomInfo(1, "LH-101", 60, False),
            ClassroomInfo(2, "LAB-1", 40, True),  # Capacity < 50
        ]
        ga = TimetableGeneticAlgorithm(
            requirements=reqs,
            classrooms=rooms,
            working_days=["Monday"],
            periods_per_day=3,
            lunch_period=2,
            seed=42,
        )
        # Force teacher + room + batch + capacity + lab conflict
        bad_chrom = [
            Gene("Monday", 1, 1, 1, 1, 1, False, 50),
            Gene("Monday", 1, 1, 2, 1, 1, True, 50),  # same teacher, room, batch, non-lab room
        ]
        fitness, hard, soft, details = ga.evaluate_fitness(bad_chrom)
        self.assertGreaterEqual(hard, 4)
        self.assertLess(fitness, 100.0)
        self.assertTrue(len(details) > 0)

    def test_end_to_end_generation_and_exports(self) -> None:
        csrf = self._login("admin", "admin123")
        gen_res = self.client.post(
            "/api/timetables/generate",
            json={
                "department_id": 1,
                "semester": 5,
                "division": "A",
                "academic_year": "2026-27",
                "periods_per_day": 7,
                "lunch_period": 4,
                "population_size": 40,
                "generations": 80,
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(gen_res.status_code, 201)
        payload = gen_res.get_json()
        tt_id = payload["timetable_id"]
        self.assertGreater(payload["generations_run"], 0)

        # PDF Export
        pdf_res = self.client.get(f"/api/timetables/{tt_id}/export/pdf")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.data.startswith(b"%PDF-1.4"))

        # Excel Export
        xlsx_res = self.client.get(f"/api/timetables/{tt_id}/export/xlsx")
        self.assertEqual(xlsx_res.status_code, 200)
        self.assertTrue(xlsx_res.data.startswith(b"PK"))


if __name__ == "__main__":
    unittest.main()
