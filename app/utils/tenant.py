"""Keep every business's data separate: business data always starts from scoped(Model), never Model.query."""
from flask import abort
from flask_login import current_user


def current_business():
    if current_user.is_authenticated:
        return current_user.business
    return None


def scoped(model):
    """Model.query limited to the signed-in user's business."""
    if not current_user.is_authenticated:
        abort(401)
    return model.query.filter(model.business_id == current_user.business_id)


def for_business(model, business_id):
    """Like scoped(), but for code that runs without a signed-in user (services called from CLI, seeding)."""
    return model.query.filter(model.business_id == business_id)


def get_scoped_or_404(model, object_id):
    obj = scoped(model).filter(model.id == object_id).first()
    if obj is None:
        abort(404)
    return obj
