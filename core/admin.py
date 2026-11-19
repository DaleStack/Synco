from sqladmin import Admin, ModelView
from core.models import User, Member, Transaction, SubscriptionPlan
from wtforms import FloatField


class UserAdmin(ModelView, model=User):
    column_list = [User.id, User.username, User.role]
    icon = "fa-solid fa-user"


class MemberAdmin(ModelView, model=Member):
    column_list = [Member.id, Member.name, Member.status, Member.subscription_end_date]
    column_searchable_list = [Member.name]
    column_sortable_list = [Member.id, Member.subscription_end_date]
    icon = "fa-solid fa-users"


class TransactionAdmin(ModelView, model=Transaction):
    column_list = [
        Transaction.id,
        Transaction.member_id,
        Transaction.amount,
        Transaction.transaction_date,
    ]
    icon = "fa-solid fa-money-bill"

    # Explicitly map the float column
    form_overrides = {"amount": FloatField}


class SubscriptionPlanAdmin(ModelView, model=SubscriptionPlan):
    column_list = [
        SubscriptionPlan.id,
        SubscriptionPlan.name,
        SubscriptionPlan.price,
        SubscriptionPlan.duration_days,
    ]
    icon = "fa-solid fa-ticket"

    # Explicitly map the float column
    form_overrides = {"price": FloatField}


def setup_admin(app, engine):
    admin = Admin(app, engine, base_url="/sysadmin", title="Synco Database Admin")

    admin.add_view(UserAdmin)
    admin.add_view(MemberAdmin)
    admin.add_view(TransactionAdmin)
    admin.add_view(SubscriptionPlanAdmin)
