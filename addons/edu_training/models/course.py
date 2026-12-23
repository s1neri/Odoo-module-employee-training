from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class TrainingCourse(models.Model):
    _name = 'edu.training.course'
    _description = 'Учебный курс'
    _order = 'date_start desc, name'

    # Допустимые переходы между состояниями курса
    TRANSITIONS = {
        'draft': ['open', 'cancelled'],
        'open': ['progress', 'cancelled'],
        'progress': ['done', 'cancelled'],
        'done': [],
        'cancelled': [],
    }

    name = fields.Char('Название курса', required=True)
    description = fields.Text('Программа курса')
    trainer_id = fields.Many2one('res.users', 'Преподаватель', required=True)
    date_start = fields.Date('Дата начала', required=True)
    date_end = fields.Date('Дата окончания', required=True)
    hours = fields.Integer('Объём, часов', default=16, required=True)
    capacity = fields.Integer('Количество мест', default=10, required=True)
    pass_score = fields.Integer('Проходной балл', default=60, required=True)
    state = fields.Selection([
        ('draft', 'Черновик'),
        ('open', 'Набор открыт'),
        ('progress', 'Идёт обучение'),
        ('done', 'Завершён'),
        ('cancelled', 'Отменён'),
    ], 'Состояние', default='draft', required=True, readonly=True, copy=False,
        group_expand=True)
    enrollment_ids = fields.One2many(
        'edu.training.enrollment', 'course_id', 'Участники')
    # store=True: вычисляется с правами системы, поэтому сотрудник видит
    # верное число мест, хотя чужие заявки ему недоступны
    seats_taken = fields.Integer(
        'Занято мест', compute='_compute_statistics', store=True)
    seats_left = fields.Integer(
        'Свободно мест', compute='_compute_statistics', store=True)
    pass_rate = fields.Float(
        'Успеваемость, %', compute='_compute_statistics', store=True,
        aggregator='avg')

    _check_dates = models.Constraint(
        'CHECK(date_end >= date_start)',
        'Дата окончания не может быть раньше даты начала.')
    _check_hours = models.Constraint(
        'CHECK(hours > 0)', 'Объём курса должен быть больше нуля.')
    _check_capacity = models.Constraint(
        'CHECK(capacity > 0)', 'Количество мест должно быть больше нуля.')
    _check_pass_score = models.Constraint(
        'CHECK(pass_score BETWEEN 0 AND 100)',
        'Проходной балл должен быть от 0 до 100.')

    @api.depends('capacity', 'enrollment_ids.state', 'enrollment_ids.result')
    def _compute_statistics(self):
        for course in self:
            taken = course.enrollment_ids.filtered(
                lambda e: e.state in ('approved', 'completed'))
            completed = taken.filtered(lambda e: e.state == 'completed')
            passed = completed.filtered(lambda e: e.result == 'passed')
            course.seats_taken = len(taken)
            course.seats_left = course.capacity - len(taken)
            course.pass_rate = (
                100.0 * len(passed) / len(completed) if completed else 0.0)

    @api.constrains('trainer_id')
    def _check_trainer(self):
        for course in self:
            if not course.trainer_id.has_group(
                    'edu_training.group_training_trainer'):
                raise ValidationError(
                    'Преподавателем можно назначить только пользователя '
                    'с ролью «Преподаватель».')
            if course.trainer_id in course.enrollment_ids.employee_id:
                raise ValidationError(
                    'Преподаватель не может быть участником своего курса.')

    @api.constrains('capacity')
    def _check_capacity_taken(self):
        for course in self:
            if course.seats_left < 0:
                raise ValidationError(
                    'Мест не может быть меньше числа участников.')

    def _is_manager(self):
        return self.env.su or self.env.user.has_group(
            'edu_training.group_training_manager')

    @api.model_create_multi
    def create(self, vals_list):
        if not self._is_manager():
            raise AccessError('Курсы создаёт только менеджер по обучению.')
        for vals in vals_list:
            vals['state'] = 'draft'
        return super().create(vals_list)

    def write(self, vals):
        manager = self._is_manager()
        if not manager:
            if set(vals) - {'state'}:
                raise AccessError('Преподаватель меняет только состояние.')
            if any(c.trainer_id != self.env.user for c in self):
                raise AccessError('Это не ваш курс.')
        new_state = vals.get('state')
        if new_state:
            for course in self.filtered(lambda c: c.state != new_state):
                if new_state not in self.TRANSITIONS[course.state]:
                    raise ValidationError('Недопустимый переход состояния.')
                if new_state in ('open', 'cancelled') and not manager:
                    raise AccessError('Требуется роль менеджера.')
                if new_state == 'progress' and not course.seats_taken:
                    raise ValidationError('Нет одобренных участников.')
                if new_state == 'done' and course.enrollment_ids.filtered(
                        lambda e: e.state == 'approved'):
                    raise ValidationError(
                        'Сначала зафиксируйте результаты всех участников.')
        result = super().write(vals)
        # Незавершённые заявки закрываются автоматически
        if new_state in ('progress', 'cancelled'):
            states = ['requested']
            if new_state == 'cancelled':
                states.append('approved')
            self.sudo().enrollment_ids.filtered(
                lambda e: e.state in states).write({'state': 'cancelled'})
        return result

    def action_open(self):
        self.write({'state': 'open'})

    def action_start(self):
        self.write({'state': 'progress'})

    def action_done(self):
        self.write({'state': 'done'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_enroll(self):
        """Кнопка «Записаться»: заявка на текущего пользователя."""
        self.ensure_one()
        enrollment = self.env['edu.training.enrollment'].create({
            'course_id': self.id,
            'employee_id': self.env.uid,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': enrollment._name,
            'res_id': enrollment.id,
            'view_mode': 'form',
        }
