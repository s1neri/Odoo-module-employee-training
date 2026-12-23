from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestTraining(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        def user(login, group):
            return cls.env['res.users'].create({
                'name': login, 'login': login,
                'group_ids': [(6, 0, [
                    cls.env.ref(f'edu_training.group_training_{group}').id])],
            })

        cls.manager = user('t_manager', 'manager')
        cls.trainer = user('t_trainer', 'trainer')
        cls.trainer2 = user('t_trainer2', 'trainer')
        cls.employee = user('t_employee', 'employee')
        cls.employee2 = user('t_employee2', 'employee')
        cls.course = cls.env['edu.training.course'].with_user(cls.manager).create({
            'name': 'Тестовый курс', 'trainer_id': cls.trainer.id,
            'date_start': '2027-01-11', 'date_end': '2027-01-15',
            'capacity': 1, 'pass_score': 60,
        })

    def _enroll(self, user):
        return self.env['edu.training.enrollment'].with_user(user).create(
            {'course_id': self.course.id})

    def _start(self):
        self.course.action_open()
        rec = self._enroll(self.employee)
        rec.with_user(self.manager).action_approve()
        self.course.with_user(self.trainer).action_start()
        return rec

    def test_01_initial_states(self):
        self.assertEqual(self.course.state, 'draft')
        self.course.action_open()
        rec = self._enroll(self.employee)
        self.assertEqual(rec.state, 'requested')
        self.assertEqual(rec.employee_id, self.employee)

    def test_02_passed_with_certificate(self):
        rec = self._start().with_user(self.trainer)
        rec.write({'score': 85, 'attendance': 90})
        rec.action_complete()
        self.assertEqual(rec.result, 'passed')
        self.assertTrue(rec.certificate_number.startswith('CERT/'))
        self.assertTrue(rec.completion_date)
        self.course.with_user(self.trainer).action_done()
        self.assertEqual(self.course.state, 'done')
        self.assertEqual(self.course.pass_rate, 100)

    def test_03_low_attendance_fails(self):
        rec = self._start().with_user(self.trainer)
        rec.write({'score': 95, 'attendance': 50})
        rec.action_complete()
        self.assertEqual(rec.result, 'failed')
        self.assertFalse(rec.certificate_number)

    def test_04_no_enrollment_in_draft(self):
        with self.assertRaises(ValidationError):
            self._enroll(self.employee)

    def test_05_capacity(self):
        self.course.action_open()
        first, second = self._enroll(self.employee), self._enroll(self.employee2)
        first.with_user(self.manager).action_approve()
        self.assertEqual(self.course.seats_left, 0)
        with self.assertRaises(ValidationError):
            second.with_user(self.manager).action_approve()

    def test_06_duplicate(self):
        self.course.action_open()
        self._enroll(self.employee)
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'):
            self._enroll(self.employee)

    def test_07_employee_cannot_approve_or_grade(self):
        self.course.action_open()
        rec = self._enroll(self.employee)
        with self.assertRaises(AccessError):
            rec.action_approve()
        with self.assertRaises(AccessError):
            rec.write({'score': 100})

    def test_08_employee_cannot_see_foreign(self):
        self.course.action_open()
        rec = self._enroll(self.employee)
        found = self.env['edu.training.enrollment'].with_user(
            self.employee2).search([])
        self.assertNotIn(rec, found)
        with self.assertRaises(AccessError):
            rec.with_user(self.employee2).read(['score'])

    def test_09_foreign_trainer(self):
        rec = self._start()
        with self.assertRaises(AccessError):
            rec.with_user(self.trainer2).write({'score': 70})

    def test_10_system_fields_protected(self):
        rec = self._start()
        with self.assertRaises(AccessError):
            rec.with_user(self.manager).write({'certificate_number': 'FAKE'})

    def test_11_invalid_transition(self):
        with self.assertRaises(ValidationError):
            self.course.action_done()

    def test_12_cannot_finish_without_results(self):
        self._start()
        with self.assertRaises(ValidationError):
            self.course.with_user(self.trainer).action_done()

    def test_13_score_range(self):
        rec = self._start().with_user(self.trainer)
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'):
            rec.write({'score': 101})
            rec.flush_recordset()

    def test_14_employee_cannot_create_course(self):
        with self.assertRaises(AccessError):
            self.course.with_user(self.employee).copy()

    def test_15_manager_sees_all_and_cancel_course(self):
        self.course.action_open()
        rec = self._enroll(self.employee)
        self.assertIn(rec, self.env['edu.training.enrollment'].with_user(
            self.manager).search([]))
        self.course.action_cancel()
        self.assertEqual(rec.state, 'cancelled')

    def test_16_result_cannot_be_forged(self):
        self.course.action_open()
        rec = self._enroll(self.employee)
        with self.assertRaises(AccessError):
            rec.write({'result': 'passed'})
        forged = self.env['edu.training.enrollment'].with_user(
            self.employee2).create(
                {'course_id': self.course.id, 'result': 'passed'})
        self.assertEqual(forged.result, 'pending')
