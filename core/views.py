from django.http import JsonResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods
from .translations import SUPPORTED_LANGUAGES


@require_http_methods(["GET", "POST"])
def set_language(request):
    """Switch UI language and persist it in session/cookie."""
    lang = request.POST.get('language') or request.GET.get('language') or request.GET.get('lang')
    next_url = request.POST.get('next') or request.GET.get('next') or request.META.get('HTTP_REFERER') or '/'
    if lang and lang in SUPPORTED_LANGUAGES:
        request.session['language'] = lang
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/x-www-form-urlencoded':
            response = JsonResponse({'status': 'ok', 'language': lang})
        elif request.method == 'POST':
            response = JsonResponse({'status': 'ok', 'language': lang})
        else:
            response = redirect(next_url)
        response.set_cookie('language', lang, max_age=60 * 60 * 24 * 365, samesite='Lax')
        return response
    return JsonResponse({'status': 'error', 'message': 'Invalid language'}, status=400)
