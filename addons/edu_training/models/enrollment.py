from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class TrainingEnrollment(models.Model):
    _name = 'edu.training.enrollment'
    _description = 'Участие в курсе'
    _order = 'create_date desc, id desc'

    MIN_ATTENDANCE = 75
    TRANSITIONS = {
        'requested': ['approved', 'rejected', 'cancelled'],
        'approved': ['completed', 'cancelled'],
        'completed': [],
        'rejected': [],
        'cancelled': [],
    }

    course_id = fields.Many2one(
        'edu.training.course', 'Курс', required=True, ondelete='restrict')
    employee_id = fields.Many2one(
        'res.users', 'Сотрудник', required=True,
        default=lambda self: self.env.user)
    trainer_id = fields.Many2one(
        related='course_id.trainer_id', string='Преподаватель', store=True)
    state = fields.Selection([
        ('requested', 'Заявка подана'),
        ('approved', 'Участие одобрено'),
        ('completed', 'Обучение завершено'),
        ('rejected', 'Отклонена'),
        ('cancelled', 'Отменена'),
    ], 'Состояние', default='requested', required=True, readonly=True,
        copy=False, group_expand=True)
    attendance = fields.Integer('Посещаемость, %', copy=False)
    score = fields.Integer('Итоговый балл', copy=False)
    completion_date = fields.Date('Дата завершения', readonly=True, copy=False)
    result = fields.Selection([
        ('pending', 'Не оценено'),
        ('passed', 'Сдано'),
        ('failed', 'Не сдано'),
    ], 'Результат', compute='_compute_result', store=True)
    certificate_number = fields.Char(
        'Номер сертификата', readonly=True, copy=False)

    _unique_participant = models.Constraint(
        'UNIQUE(course_id, employee_id)',
        'Сотрудник уже записан на этот курс.')
    _check_score = models.Constraint(
        'CHECK(score BETWEEN 0 AND 100)', 'Балл должен быть от 0 до 100.')
    _check_attendance = models.Constraint(
        'CHECK(attendance BETWEEN 0 AND 100)',
        'Посещаемость должна быть от 0 до 100 %.')

    @api.depends('course_id.name', 'employee_id.name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f'{rec.employee_id.name} — {rec.course_id.name}'

    @api.depends('state', 'score', 'attendance', 'course_id.pass_score')
    def _compute_result(self):
        for rec in self:
            if rec.state != 'completed':
                rec.result = 'pending'
            elif (rec.score >= rec.course_id.pass_score
                    and rec.attendance >= self.MIN_ATTENDANCE):
                rec.result = 'passed'
            else:
                rec.result = 'failed'

    @api.constrains('course_id', 'employee_id')
    def _check_not_trainer(self):
        for rec in self:
            if rec.employee_id == rec.course_id.trainer_id:
                raise ValidationError(
                    'Преподаватель не может быть участником своего курса.')

    def _is_manager(self):
        return self.env.su or self.env.user.has_group(
            'edu_training.group_training_manager')

    @api.model_create_multi
    def create(self, vals_list):
        manager = self._is_manager()
        for vals in vals_list:
            if not manager:
                vals['employee_id'] = self.env.uid
            # Новая запись всегда начинается с заявки без результатов
            vals.update({
                'state': 'requested', 'score': 0, 'attendance': 0,
                'completion_date': False, 'certificate_number': False,
            })
            # Результат вычисляет только система
            vals.pop('result', None)
            vals.pop('trainer_id', None)
            course = self.env['edu.training.course'].browse(vals['course_id'])
            if course.sudo().state != 'open':
                raise ValidationError('Набор на курс закрыт.')
        return super().create(vals_list)

    def write(self, vals):
        if {'course_id', 'employee_id'} & set(vals):
            raise AccessError('Курс и участника изменить нельзя.')
        if {'result', 'trainer_id', 'completion_date',
                'certificate_number'} & set(vals):
            raise AccessError('Это поле заполняется системой.')
        manager = self._is_manager()
        for rec in self:
            is_trainer = rec.course_id.trainer_id == self.env.user
            is_owner = rec.employee_id == self.env.user
            new_state = vals.get('state', rec.state)
            if {'score', 'attendance'} & set(vals):
                if not (manager or is_trainer):
                    raise AccessError(
                        'Оценки выставляет преподаватель курса.')
                if rec.state != 'approved' or rec.course_id.state != 'progress':
                    raise ValidationError(
                        'Оценки выставляются только во время обучения.')
            if new_state == rec.state:
                super(TrainingEnrollment, rec).write(vals)
                continue
            if new_state not in self.TRANSITIONS[rec.state]:
                raise ValidationError('Недопустимый переход состояния.')
            if new_state in ('approved', 'rejected') and not manager:
                raise AccessError('Заявки рассматривает только менеджер.')
            if new_state == 'cancelled' and not (manager or is_owner):
                raise AccessError('Отменить можно только свою заявку.')
            if new_state == 'completed':
                if not (manager or is_trainer):
                    raise AccessError(
                        'Обучение завершает преподаватель курса.')
                if rec.course_id.state != 'progress':
                    raise ValidationError('Курс ещё не начат.')
            if new_state == 'approved':
                if rec.course_id.state != 'open':
                    raise ValidationError('Набор на курс закрыт.')
                if rec.course_id.seats_left <= 0:
                    raise ValidationError('Свободных мест нет.')
            # По одной записи, чтобы проверка мест учитывала предыдущие
            values = dict(vals)
            if new_state == 'completed':
                values['completion_date'] = fields.Date.context_today(rec)
            super(TrainingEnrollment, rec).write(values)
            if new_state == 'completed' and rec.result == 'passed':
                number = self.env['ir.sequence'].sudo().next_by_code(
                    'edu.training.certificate')
                super(TrainingEnrollment, rec).write(
                    {'certificate_number': number})
        return True

    def action_approve(self):
        self.write({'state': 'approved'})

    def action_reject(self):
        self.write({'state': 'rejected'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_complete(self):
        self.write({'state': 'completed'})
