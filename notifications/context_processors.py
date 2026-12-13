from .models import Notification
from .services import localize_notifications


def notification_summary(request):
    if not request.user.is_authenticated:
        return {
            'navbar_notifications': [],
            'navbar_unread_count': 0,
        }

    notifications = Notification.objects.filter(user=request.user)
    if request.user.company_id:
        notifications = notifications.filter(company_id=request.user.company_id)

    unread_count = notifications.filter(read=False).count()
    latest = localize_notifications(
        notifications[:5],
        getattr(request, 'LANGUAGE_CODE', 'uz'),
    )
    return {
        'navbar_notifications': latest,
        'navbar_unread_count': unread_count,
    }
