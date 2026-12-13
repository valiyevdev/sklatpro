from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.translations import get_translation
from .models import Notification
from .services import localize_notifications


def _user_notifications(user):
    notifications = Notification.objects.filter(user=user)
    company = user.company
    if company:
        notifications = notifications.filter(company=company)
    return notifications


def _return_to_list(request):
    target = request.POST.get('next', '')
    if target and url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(target)
    return redirect('notifications:notification_list')


@login_required
@never_cache
def notification_list(request):
    notifications = _user_notifications(request.user)
    has_notifications = notifications.exists()
    unread_count = notifications.filter(read=False).count()
    current_filter = request.GET.get('filter', 'all')
    if current_filter not in {'all', 'unread', 'read'}:
        current_filter = 'all'
    if current_filter == 'unread':
        notifications = notifications.filter(read=False)
    elif current_filter == 'read':
        notifications = notifications.filter(read=True)

    page_obj = Paginator(notifications, 25).get_page(request.GET.get('page'))
    language = getattr(request, 'LANGUAGE_CODE', 'uz')
    page_notifications = localize_notifications(page_obj.object_list, language)

    return render(request, 'notifications/notification_list.html', {
        'notifications': page_notifications,
        'page_obj': page_obj,
        'unread_count': unread_count,
        'current_filter': current_filter,
        'current_url': request.get_full_path(),
        'has_notifications': has_notifications,
        'unread_summary': f'{unread_count} {get_translation("unread_count", language)}',
        'mark_all_button_id': 'notificationMarkAllButton' if unread_count else '',
        'clear_button_id': 'notificationClearButton' if has_notifications else '',
    })


@login_required
@never_cache
@require_POST
def notification_read(request, pk):
    notification = get_object_or_404(_user_notifications(request.user), pk=pk)
    if not notification.read:
        notification.read = True
        notification.save(update_fields=['read'])
    return _return_to_list(request)


@login_required
@never_cache
@require_POST
def notification_mark_all_read(request):
    _user_notifications(request.user).filter(read=False).update(read=True)
    messages.success(request, get_translation(
        'notifications_mark_all_success',
        getattr(request, 'LANGUAGE_CODE', 'uz'),
    ))
    return _return_to_list(request)


@login_required
@never_cache
@require_POST
def notification_delete(request, pk):
    notification = get_object_or_404(_user_notifications(request.user), pk=pk)
    notification.delete()
    messages.success(request, get_translation(
        'notification_deleted_success',
        getattr(request, 'LANGUAGE_CODE', 'uz'),
    ))
    return _return_to_list(request)


@login_required
@never_cache
@require_POST
def notification_clear(request):
    _user_notifications(request.user).delete()
    messages.success(request, get_translation(
        'notifications_cleared_success',
        getattr(request, 'LANGUAGE_CODE', 'uz'),
    ))
    return _return_to_list(request)
