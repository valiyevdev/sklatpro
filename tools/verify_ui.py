"""Strict Playwright verification for the Uzbek POS workspace."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.translations import get_translation


BASE_URL = os.environ.get("SKLAT_BASE_URL", "http://127.0.0.1:8000")
CHROMIUM_EXECUTABLE = os.environ.get("SKLAT_CHROMIUM_EXECUTABLE", "")
POS_PATH = os.environ.get("SKLAT_POS_PATH", "/pos/workspace/")
INVENTORY_PATH = os.environ.get("SKLAT_INVENTORY_PATH", "/inventory/table/")
EMPLOYEES_PATH = os.environ.get("SKLAT_EMPLOYEES_PATH", "/users/employees/")
EMAIL = os.environ.get("SKLAT_DEMO_EMAIL", "demo@sklat.local")
PASSWORD = os.environ.get("SKLAT_DEMO_PASSWORD", "demo12345")
TERMINAL_ID = os.environ.get("SKLAT_TERMINAL_ID", "")
SCREEN_DIR = Path(__file__).resolve().parent / "screens"
VIEWPORTS = ((1024, 768), (1280, 720), (1440, 900), (1536, 864), (1920, 1080), (390, 844))
INVENTORY_VIEWPORTS = ((1280, 720), (1536, 864), (1920, 1080), (390, 844))
EMPLOYEE_VIEWPORTS = ((1280, 720), (1024, 768), (390, 844))
EMPLOYEE_LANGUAGES = ("uz", "uz_cyr", "ru", "en")
EMPLOYEE_TRANSLATION_KEYS = (
    "employees",
    "employees_subtitle",
    "employee_filters",
    "search_placeholder",
    "all_roles",
    "employee_filter_button",
    "employee_table_name",
    "employee_table_email",
    "employee_table_phone",
    "employee_table_role",
    "employee_table_status",
    "employee_table_created",
    "employee_table_actions",
    "employee_status_active",
    "employee_role_company_admin",
    "employee_role_manager",
    "employee_role_staff",
    "employee_role_viewer",
    "add_employee",
    "edit_employee",
    "employee_create_subtitle",
    "employee_edit_subtitle",
    "employee_delete_title",
    "employee_delete_confirmation",
    "first_name",
    "last_name",
    "email",
    "phone",
    "role",
    "employee_password_label",
    "employee_confirm_password_label",
    "employee_first_name_placeholder",
    "employee_last_name_placeholder",
    "employee_email_placeholder",
    "employee_phone_placeholder",
    "employee_select_role",
    "employee_password_placeholder",
    "employee_confirm_password_placeholder",
    "cancel",
    "save",
)


def login_if_needed(page: Page) -> None:
    if "/login" not in page.url:
        return
    page.locator('input[name="username"]').fill(EMAIL)
    page.locator('input[name="password"]').fill(PASSWORD)
    page.locator('button[type="submit"], input[type="submit"]').first.click()
    page.wait_for_load_state("networkidle")


STRICT_AUDIT = r"""() => {
    const visible = (node) => {
        const style = getComputedStyle(node);
        const box = node.getBoundingClientRect();
        return style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity) !== 0 && box.width > 0 && box.height > 0;
    };
    const label = (node) => node.getAttribute('aria-label') || node.innerText?.trim().slice(0, 80) || node.tagName.toLowerCase();
    const activeModal = document.querySelector('.pos-modal-overlay.active');
    const interactive = [...document.querySelectorAll('button,a,input,select,[role="button"],.pos-pill,.pos-category-pill,.pos-stock-badge')].filter(node => visible(node) && (!activeModal || activeModal.contains(node)));
    const failures = [];
    if (document.documentElement.scrollWidth > innerWidth + 1) failures.push({type:'page-horizontal-overflow', selector:'html', numbers:`scrollWidth=${document.documentElement.scrollWidth}, width=${innerWidth}`});
    for (const node of interactive) {
        const box = node.getBoundingClientRect();
        if (box.left < -1 || box.right > innerWidth + 1) failures.push({type:'viewport-boundary', selector:label(node), numbers:`left=${box.left.toFixed(1)}, right=${box.right.toFixed(1)}, width=${innerWidth}`});
    }
    const isParent = (a, b) => a.contains(b) || b.contains(a);
    for (let i = 0; i < interactive.length; i++) for (let j = i + 1; j < interactive.length; j++) {
        const a = interactive[i], b = interactive[j];
        if (isParent(a, b)) continue;
        const ar = a.getBoundingClientRect(), br = b.getBoundingClientRect();
        const w = Math.min(ar.right, br.right) - Math.max(ar.left, br.left);
        const h = Math.min(ar.bottom, br.bottom) - Math.max(ar.top, br.top);
        if (w > 2 && h > 2) failures.push({type:'interactive-intersection', selector:`${label(a)} <> ${label(b)}`, numbers:`intersection=${w.toFixed(1)}x${h.toFixed(1)}`});
    }
    const textNodes = [...document.querySelectorAll('button,a,[role="button"],label,span,strong,p,h1,h2,h3')].filter(visible);
    for (const node of textNodes) {
        if (node.closest('[data-allow-truncate]')) continue;
        if (node.scrollWidth > node.clientWidth + 1) failures.push({type:'text-clipping', selector:label(node), numbers:`scrollWidth=${node.scrollWidth}, clientWidth=${node.clientWidth}`});
        const style = getComputedStyle(node), line = parseFloat(style.lineHeight) || 16, padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
        if (node.matches('.pos-pill,.pos-stock-badge,.pos-category-pill,.pos-product-meta span') && node.scrollHeight - padding > line * 1.8) failures.push({type:'chip-wrap', selector:label(node), numbers:`contentHeight=${node.scrollHeight - padding}, lineHeight=${line}`});
        if (/\bUZS\b|\d,\d{3}(?:,\d{3})*/.test(node.innerText || '')) failures.push({type:'money-format', selector:label(node), numbers:node.innerText.trim().slice(0, 100)});
    }
    for (const node of interactive.filter(n => n.closest('.pos-topbar') && n.matches('button,a,.pos-pill,.pos-back-btn'))) {
        if (node.closest('[data-allow-wrap]')) continue;
        const style = getComputedStyle(node), box = node.getBoundingClientRect();
        const lineHeight = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2;
        const padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
        if (node.scrollHeight - padding > lineHeight * 1.6 + 2) failures.push({type:'header-button-wrap', selector:label(node), numbers:`contentHeight=${node.scrollHeight - padding}, lineHeight=${lineHeight.toFixed(1)}`});
    }
    const allowedScroll = '#product-grid,#cart-items,#pos-catalog-area';
    for (const node of [...document.querySelectorAll('*')].filter(visible)) {
        if (node.matches(allowedScroll) || node.closest(allowedScroll)) continue;
        const style = getComputedStyle(node);
        if ((style.overflowY === 'auto' || style.overflowY === 'scroll' || style.overflowX === 'auto' || style.overflowX === 'scroll') && (node.scrollHeight > node.clientHeight + 1 || node.scrollWidth > node.clientWidth + 1)) failures.push({type:'unexpected-scrollbar', selector:label(node), numbers:`scroll=${node.scrollWidth}x${node.scrollHeight}, client=${node.clientWidth}x${node.clientHeight}`});
    }
    for (const select of document.querySelectorAll('select')) if (visible(select) && select.scrollWidth > select.clientWidth + 1) failures.push({type:'select-clipping', selector:label(select), numbers:`scrollWidth=${select.scrollWidth}, clientWidth=${select.clientWidth}`});
    return failures;
}"""


INVENTORY_AUDIT = """() => {
    const root = document.querySelector('#main-content') || document;
    const visible = (node) => {
        const style = getComputedStyle(node);
        const box = node.getBoundingClientRect();
        return style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity) !== 0 && box.width > 0 && box.height > 0;
    };
    const label = (node) => node.getAttribute('aria-label') || node.innerText?.trim().slice(0, 60) || node.tagName.toLowerCase();
    const failures = [];
    const add = (type, selector, numbers) => failures.push({type, selector, numbers});
    if (document.documentElement.scrollWidth > innerWidth + 1) add('page-horizontal-overflow', 'html', `scrollWidth=${document.documentElement.scrollWidth}, width=${innerWidth}`);
    const interactive = [...root.querySelectorAll('a,button,input,select')].filter(visible);
    for (const node of interactive) {
        const box = node.getBoundingClientRect();
        if (box.left < -1 || box.right > innerWidth + 1) add('viewport-boundary', label(node), `left=${box.left.toFixed(1)}, right=${box.right.toFixed(1)}, width=${innerWidth}`);
    }
    const isParent = (a, b) => a.contains(b) || b.contains(a);
    for (let i = 0; i < interactive.length; i++) for (let j = i + 1; j < interactive.length; j++) {
        const a = interactive[i], b = interactive[j];
        if (isParent(a, b)) continue;
        const ar = a.getBoundingClientRect(), br = b.getBoundingClientRect();
        const w = Math.min(ar.right, br.right) - Math.max(ar.left, br.left);
        const h = Math.min(ar.bottom, br.bottom) - Math.max(ar.top, br.top);
        if (w > 2 && h > 2) add('interactive-intersection', `${label(a)} <> ${label(b)}`, `intersection=${w.toFixed(1)}x${h.toFixed(1)}`);
    }
    const text = [...root.querySelectorAll('.page-title,.invt-count,.invt-count *,.invt-price,.invt-status,.invt-label,.invt-stat__value,.invt-btn,.fp-label,.fp-btn,.fp-toggle,.fp-result,.fp-chip,.custom-select-label,.custom-select-option-label')].filter(visible);
    for (const node of text) {
        if (node.closest('[data-allow-truncate]')) continue;
        if (node.scrollWidth > node.clientWidth + 1) add('text-clipping', label(node), `scrollWidth=${node.scrollWidth}, clientWidth=${node.clientWidth}`);
    }
    for (const node of [...root.querySelectorAll('.fp-btn,.fp-toggle')].filter(visible)) {
        if (node.scrollHeight > node.clientHeight + 2) add('button-wrap', label(node), `scrollHeight=${node.scrollHeight}, clientHeight=${node.clientHeight}`);
    }
    for (const node of [...root.querySelectorAll('.fp-select__control,.fp-search__input')].filter(visible)) {
        if (node.scrollWidth > node.clientWidth + 1) add('field-clipping', label(node), `scrollWidth=${node.scrollWidth}, clientWidth=${node.clientWidth}`);
    }
    const card = root.querySelector('.invt-table-card');
    const table = root.querySelector('.invt-table-card .table-pro');
    const tableVisible = card && visible(card);
    if (tableVisible && table) {
        if (table.scrollWidth > table.clientWidth + 1) add('table-overflow', '.table-pro', `scrollWidth=${table.scrollWidth}, clientWidth=${table.clientWidth}`);
        for (const node of [...table.querySelectorAll('thead th')].filter(visible)) if (node.scrollWidth > node.clientWidth + 1) add('header-clipping', label(node), `scrollWidth=${node.scrollWidth}, clientWidth=${node.clientWidth}`);
        const numHead = table.querySelector('thead th.invt-col--num');
        if (numHead && getComputedStyle(numHead).textAlign !== 'right') add('numeric-align', 'thead numeric', getComputedStyle(numHead).textAlign);
        const numCell = table.querySelector('tbody td.invt-col--num');
        if (numCell && getComputedStyle(numCell).textAlign !== 'right') add('numeric-align', 'tbody numeric', getComputedStyle(numCell).textAlign);
        if (!table.querySelector('tbody .table-pro__row')) add('empty-table', '.table-pro', 'no rows');
    }
    const cards = [...root.querySelectorAll('.invt-card')].filter(visible).length;
    if (!tableVisible && cards === 0) add('empty-cards', '.invt-cards', 'no cards');
    for (const node of [...root.querySelectorAll('.invt-price')].filter(visible)) {
        if (!/^\\d{1,3}( \\d{3})* so'm$/.test(node.innerText.trim())) add('money-format', label(node), node.innerText.trim());
    }
    return {failures, tableVisible, cards, rows: tableVisible ? table.querySelectorAll('.table-pro__row').length : 0};
}"""


EMPLOYEE_AUDIT = """() => {
    const failures = [];
    const add = (type, selector, numbers) => failures.push({type, selector, numbers});
    const visible = (node) => {
        const style = getComputedStyle(node);
        const box = node.getBoundingClientRect();
        return style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity) !== 0 && box.width > 0 && box.height > 0;
    };
    const label = (node) => node.getAttribute('aria-label') || node.innerText?.trim().slice(0, 60) || node.tagName.toLowerCase();
    const root = document.querySelector('.employees-page');
    if (!root) return {failures: [{type:'missing-page', selector:'.employees-page', numbers:'not found'}], rows: 0};

    if (document.documentElement.scrollWidth > innerWidth + 1) add('page-horizontal-overflow', 'html', `scrollWidth=${document.documentElement.scrollWidth}, width=${innerWidth}`);
    const wrap = root.querySelector('.employee-table-wrap');
    if (!wrap || getComputedStyle(wrap).overflowX !== 'auto') add('table-scroll', '.employee-table-wrap', wrap ? getComputedStyle(wrap).overflowX : 'missing');
    if (wrap) {
        const style = wrap.getAttribute('style') || '';
        for (const part of ['overflow-x: auto', '-webkit-overflow-scrolling: touch', 'width: 100%', 'max-width: 100%']) {
            if (!style.includes(part)) add('scroll-style', '.employee-table-wrap', part);
        }
    }

    const table = root.querySelector('.employees-table');
    const rows = [...table.querySelectorAll('tbody tr')].filter(visible);
    if (!rows.length) add('empty-table', '.employees-table', 'no visible rows');
    const header = table.querySelector('thead th');
    const row = rows[0];
    const tokenColor = (name) => {
        const probe = document.createElement('div');
        probe.style.backgroundColor = `var(${name})`;
        document.body.appendChild(probe);
        const value = getComputedStyle(probe).backgroundColor;
        probe.remove();
        return value;
    };
    if (header && row) {
        const headBg = getComputedStyle(header).backgroundColor;
        const rowBg = getComputedStyle(row).backgroundColor;
        if (headBg === rowBg) add('hover-header-clash', 'tbody tr:hover', `header=${headBg}, row=${rowBg}`);
        if (headBg === 'rgba(0, 0, 0, 0)' || rowBg === 'rgba(0, 0, 0, 0)') add('hover-tint-missing', 'tbody tr:hover', `header=${headBg}, row=${rowBg}`);
        if (rowBg === tokenColor('--bg-surface-hover')) add('hover-blend', 'tbody tr:hover', rowBg);
        const cell = row.querySelector('td');
        const cellBorder = getComputedStyle(cell).borderBottomColor;
        if (cellBorder === 'rgba(0, 0, 0, 0)' || cellBorder === headBg) add('row-border', 'tbody td', cellBorder);
        if (getComputedStyle(cell).borderLeftColor === headBg) add('hover-accent', 'tbody td:first-child', getComputedStyle(cell).borderLeftColor);
    }

    if (document.documentElement.dataset.theme === 'dark') {
        const darkSurfaces = [
            [document.body, '--bg-page', 'body'],
            [root.querySelector('.employee-filter-card'), '--bg-surface', 'filter-card'],
            [root.querySelector('.employee-table-card'), '--bg-surface', 'table-card'],
            [document.getElementById('employee-search'), '--bg-surface', 'search-input'],
            [document.getElementById('employee-role-filter'), '--bg-surface', 'role-select'],
        ];
        for (const [node, token, name] of darkSurfaces) {
            if (!node) continue;
            const actual = getComputedStyle(node).backgroundColor;
            if (actual !== tokenColor(token)) add('dark-surface', name, `${actual} != ${token}`);
        }
    }

    const parseRgb = (value) => (value.match(/\\d+(\\.\\d+)?/g) || []).slice(0, 3).map(Number);
    const edit = root.querySelector('.employee-action-btn--edit');
    const del = root.querySelector('.employee-action-btn--delete');
    if (!edit || !del) add('missing-actions', '.employee-row-actions', 'edit/delete button missing');
    else {
        const editStyle = getComputedStyle(edit);
        const delStyle = getComputedStyle(del);
        const [er, eg, eb] = parseRgb(editStyle.color);
        const [dr, dg, db] = parseRgb(delStyle.color);
        if (!(eb > er && eg > er)) add('edit-icon-color', '.employee-action-btn--edit', editStyle.color);
        if (!(dr > dg && dr > db)) add('delete-icon-color', '.employee-action-btn--delete', delStyle.color);
        if (editStyle.backgroundColor === 'rgba(0, 0, 0, 0)') add('edit-frame', '.employee-action-btn--edit', editStyle.backgroundColor);
        if (delStyle.backgroundColor === 'rgba(0, 0, 0, 0)') add('delete-frame', '.employee-action-btn--delete', delStyle.backgroundColor);
        if (edit.querySelector('span') || del.querySelector('span')) add('action-text-label', '.employee-row-actions', 'text label inside icon button');
    }

    const create = document.getElementById('employeeCreateButton');
    if (!create) add('missing-create', '#employeeCreateButton', 'not found');
    else {
        const style = getComputedStyle(create);
        if (!style.backgroundImage.includes('linear-gradient')) add('create-gradient', '#employeeCreateButton', style.backgroundImage);
        if (style.boxShadow === 'none') add('create-shadow', '#employeeCreateButton', 'none');
        if (parseRgb(style.borderTopColor).length !== 3) add('create-border', '#employeeCreateButton', style.borderTopColor);
    }

    const interactive = [...root.querySelectorAll('button,a,input,select')].filter(visible);
    const isParent = (a, b) => a.contains(b) || b.contains(a);
    for (let i = 0; i < interactive.length; i++) for (let j = i + 1; j < interactive.length; j++) {
        const a = interactive[i], b = interactive[j];
        if (isParent(a, b)) continue;
        const ar = a.getBoundingClientRect(), br = b.getBoundingClientRect();
        const w = Math.min(ar.right, br.right) - Math.max(ar.left, br.left);
        const h = Math.min(ar.bottom, br.bottom) - Math.max(ar.top, br.top);
        if (w > 2 && h > 2) add('interactive-intersection', `${label(a)} <> ${label(b)}`, `intersection=${w.toFixed(1)}x${h.toFixed(1)}`);
    }
    for (const node of [...root.querySelectorAll('button,a,span,h1,p')].filter(visible)) {
        if (node.closest('[data-allow-truncate]') || node.closest('.employee-table-wrap')) continue;
        if (node.scrollWidth > node.clientWidth + 1) add('text-clipping', label(node), `scrollWidth=${node.scrollWidth}, clientWidth=${node.clientWidth}`);
    }
    return {failures, rows: rows.length};
}"""


EMPLOYEE_MODAL_AUDIT = """async () => {
    const failures = [];
    const add = (type, selector, numbers) => failures.push({type, selector, numbers});
    const modal = document.querySelector('.employee-modal:not([hidden])');
    if (!modal) return {failures: [{type:'modal-not-open', selector:'.employee-modal', numbers:'hidden'}]};
    const root = document.documentElement;
    const dark = (root.dataset.theme || (root.classList.contains('dark') ? 'dark' : 'light')) === 'dark';
    const colorOfVar = (name) => {
        const probe = document.createElement('span');
        probe.style.color = `var(${name})`;
        document.body.appendChild(probe);
        const value = getComputedStyle(probe).color;
        probe.remove();
        return value;
    };
    const labelColor = colorOfVar(dark ? '--gray-600' : '--info-700');
    const requiredColor = colorOfVar(dark ? '--info-300' : '--info-600');
    const placeholderColor = colorOfVar('--gray-500');
    const selectPlaceholderColor = colorOfVar(dark ? '--info-300' : '--info-700');
    const focusBorder = colorOfVar('--primary-500');
    const secondaryBorder = colorOfVar('--border-input');
    const style = getComputedStyle(modal);
    if (style.backgroundColor !== 'rgba(2, 6, 23, 0.72)') add('modal-backdrop', '.employee-modal', style.backgroundColor);
    if (!/blur\\(4px\\)/.test(style.backdropFilter || style.webkitBackdropFilter || '')) add('modal-backdrop-blur', '.employee-modal', style.backdropFilter || style.webkitBackdropFilter);
    if (style.zIndex !== '999') add('modal-z-index', '.employee-modal', style.zIndex);
    if (style.animationName !== 'none') add('modal-animation', '.employee-modal', style.animationName);
    const dialog = modal.querySelector('.employee-modal-dialog');
    const box = dialog.getBoundingClientRect();
    if (box.left < -1 || box.right > innerWidth + 1) add('modal-viewport-boundary', '.employee-modal-dialog', `left=${box.left.toFixed(1)}, right=${box.right.toFixed(1)}, width=${innerWidth}`);
    if (box.top < -1 || box.bottom > innerHeight + 1) add('modal-viewport-height', '.employee-modal-dialog', `top=${box.top.toFixed(1)}, bottom=${box.bottom.toFixed(1)}, height=${innerHeight}`);
    if (dialog.scrollWidth > dialog.clientWidth + 1) add('modal-overflow', '.employee-modal-dialog', `scrollWidth=${dialog.scrollWidth}, clientWidth=${dialog.clientWidth}`);
    const header = modal.querySelector('.employee-modal-header');
    if (!header || !getComputedStyle(header).boxShadow.includes('inset')) add('modal-header-accent', '.employee-modal-header', header ? getComputedStyle(header).boxShadow : 'missing');
    const title = modal.querySelector('.employee-modal-title');
    if (!title || !title.innerText.trim()) add('modal-title', '.employee-modal-title', 'empty');
    const subtitle = modal.querySelector('.employee-modal-subtitle');
    if (subtitle && getComputedStyle(subtitle).color !== selectPlaceholderColor) add('modal-subtitle-accent', '.employee-modal-subtitle', getComputedStyle(subtitle).color);
    const labels = [...modal.querySelectorAll('label.input-pro-label')];
    if (!labels.length) add('modal-labels', 'label.input-pro-label', 'missing');
    for (const label of labels) {
        if (!label.innerText.trim()) add('modal-label-empty', label.getAttribute('for') || 'label', 'empty');
        if (getComputedStyle(label).color !== labelColor) add('modal-label-color', label.getAttribute('for') || 'label', `${getComputedStyle(label).color} != ${labelColor}`);
    }
    for (const marker of modal.querySelectorAll('.employee-required')) {
        if (marker.innerText.trim() !== '*') add('modal-required-marker', marker.parentElement.getAttribute('for') || 'label', marker.innerText.trim());
        if (getComputedStyle(marker).color !== requiredColor) add('modal-required-color', marker.parentElement.getAttribute('for') || 'label', `${getComputedStyle(marker).color} != ${requiredColor}`);
    }
    for (const field of modal.querySelectorAll('input.input-pro[placeholder]')) {
        const color = getComputedStyle(field, '::placeholder').color;
        if (color !== placeholderColor) add('modal-placeholder', field.id || field.name, `${color} != ${placeholderColor}`);
    }
    for (const field of modal.querySelectorAll('select.input-pro:invalid')) {
        const color = getComputedStyle(field).color;
        if (color !== selectPlaceholderColor) add('modal-select-placeholder', field.id || field.name, `${color} != ${selectPlaceholderColor}`);
    }
    const scrollTop = dialog.scrollTop;
    for (const field of modal.querySelectorAll('input.input-pro, select.input-pro')) {
        field.focus();
        await new Promise(resolve => setTimeout(resolve, 250));
        const focused = getComputedStyle(field);
        if (focused.borderTopColor !== focusBorder) add('modal-focus-border', field.id || field.name, `${focused.borderTopColor} != ${focusBorder}`);
        if (!focused.boxShadow || focused.boxShadow === 'none' || focused.boxShadow.includes('rgba(0, 0, 0, 0) 0px 0px 0px 0px') || !focused.boxShadow.includes('3px')) add('modal-focus-ring', field.id || field.name, focused.boxShadow);
        field.blur();
    }
    dialog.scrollTop = scrollTop;
    const secondary = modal.querySelector('.employee-modal-footer .btn-pro-secondary');
    if (secondary && getComputedStyle(secondary).borderTopColor !== secondaryBorder) add('modal-cancel-border', '.btn-pro-secondary', getComputedStyle(secondary).borderTopColor);
    const primary = modal.querySelector('.employee-modal-footer .btn-pro-primary');
    if (primary && getComputedStyle(primary).borderTopColor !== focusBorder) add('modal-save-border', '.btn-pro-primary', getComputedStyle(primary).borderTopColor);
    const visible = [...modal.querySelectorAll('button,a,input,select')].filter(node => {
        const s = getComputedStyle(node), b = node.getBoundingClientRect();
        return s.display !== 'none' && s.visibility !== 'hidden' && b.width > 0 && b.height > 0;
    });
    const isParent = (a, b) => a.contains(b) || b.contains(a);
    for (let i = 0; i < visible.length; i++) for (let j = i + 1; j < visible.length; j++) {
        const a = visible[i], b = visible[j];
        if (isParent(a, b)) continue;
        const ar = a.getBoundingClientRect(), br = b.getBoundingClientRect();
        const w = Math.min(ar.right, br.right) - Math.max(ar.left, br.left);
        const h = Math.min(ar.bottom, br.bottom) - Math.max(ar.top, br.top);
        if (w > 2 && h > 2) add('modal-control-overlap', a.getAttribute('aria-label') || a.innerText.slice(0, 30), `intersection=${w.toFixed(1)}x${h.toFixed(1)}`);
    }
    return {failures, title: title ? title.innerText.trim() : '', labelColor, requiredColor, placeholderColor, focusBorder};
}"""


EMPLOYEE_SCROLL_CHECK = """() => {
    const wrap = document.querySelector('.employee-table-wrap');
    if (!wrap) return {failures: [{type:'missing-scroll-wrap', selector:'.employee-table-wrap', numbers:'not found'}]};
    wrap.scrollLeft = wrap.scrollWidth;
    const last = document.querySelector('.employees-table thead th:last-child');
    const button = document.querySelector('.employee-action-btn--delete');
    const box = button.getBoundingClientRect();
    const failures = [];
    if (last && getComputedStyle(last).display === 'none') failures.push({type:'actions-hidden', selector:'thead th:last-child', numbers:'display:none'});
    if (box.right > innerWidth + 1 || box.left < -1) failures.push({type:'actions-unreachable', selector:'.employee-action-btn--delete', numbers:`left=${box.left.toFixed(1)}, right=${box.right.toFixed(1)}, width=${innerWidth}`});
    return {failures, scrollLeft: wrap.scrollLeft, maxScroll: wrap.scrollWidth - wrap.clientWidth};
}"""


def verify_employees_viewport(page: Page, width: int, height: int) -> dict:
    console_errors: list[str] = []
    failed_requests: list[str] = []
    failures: list[dict] = []
    page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: console_errors.append(f"pageerror: {error}"))
    page.on("response", lambda response: failed_requests.append(f"{response.status} {response.url}") if response.status >= 400 else None)
    url = f"{BASE_URL}{EMPLOYEES_PATH}"
    page.goto(url, wait_until="domcontentloaded")
    login_if_needed(page)
    page.goto(url, wait_until="domcontentloaded")
    page.locator(".employees-table").wait_for(state="visible", timeout=15000)
    page.wait_for_timeout(300)

    page.locator(".employees-table tbody tr").first.hover()
    page.wait_for_timeout(150)
    audit = page.evaluate(EMPLOYEE_AUDIT)
    failures.extend(audit["failures"])
    shot = SCREEN_DIR / f"employees-{width}x{height}.png"
    page.screenshot(path=str(shot), full_page=True)

    scroll_state = page.evaluate(EMPLOYEE_SCROLL_CHECK)
    failures.extend(scroll_state["failures"])
    if width < 768:
        scrolled_shot = SCREEN_DIR / f"employees-scrolled-{width}x{height}.png"
        page.screenshot(path=str(scrolled_shot), full_page=False)
    else:
        scrolled_shot = ""

    try:
        page.locator("#employeeCreateButton").click()
        modal = page.evaluate(EMPLOYEE_MODAL_AUDIT)
        failures.extend(modal["failures"])
        modal_shot = SCREEN_DIR / f"employees-modal-{width}x{height}.png"
        page.screenshot(path=str(modal_shot), full_page=False)
        page.keyboard.press("Escape")
        page.wait_for_timeout(120)
        if page.locator(".employee-modal:not([hidden])").count():
            failures.append({"type": "modal-close", "selector": ".employee-modal", "numbers": "stayed open"})
    except Exception as exc:
        modal_shot = ""
        failures.append({"type": "interaction-exception", "selector": "create modal", "numbers": str(exc)})

    try:
        page.locator(".employee-action-btn--edit").first.click()
        edit_modal = page.evaluate(EMPLOYEE_MODAL_AUDIT)
        failures.extend(
            {"type": f"edit-{item['type']}", "selector": item["selector"], "numbers": item["numbers"]}
            for item in edit_modal["failures"]
        )
        edit_shot = SCREEN_DIR / f"employees-modal-edit-{width}x{height}.png"
        page.screenshot(path=str(edit_shot), full_page=False)
        page.keyboard.press("Escape")
        page.wait_for_timeout(120)
        if page.locator(".employee-modal:not([hidden])").count():
            failures.append({"type": "edit-modal-close", "selector": ".employee-modal", "numbers": "stayed open"})
    except Exception as exc:
        edit_shot = ""
        failures.append({"type": "interaction-exception", "selector": "edit modal", "numbers": str(exc)})

    if width < 768:
        try:
            page.locator(".mobile-lang-toggle").click()
            if not page.locator("#mobileLangPanel.show").count():
                failures.append({"type": "mobile-language-panel", "selector": "#mobileLangPanel", "numbers": "did not open"})
            page.locator(".mobile-lang-toggle").evaluate("(el) => el.click()")
        except Exception as exc:
            failures.append({"type": "mobile-language-panel", "selector": ".mobile-lang-toggle", "numbers": str(exc)})

    if width in (1280, 390):
        for language in EMPLOYEE_LANGUAGES:
            try:
                if width < 768:
                    option = page.locator(f'.mobile-lang-option[data-lang-code="{language}"]')
                else:
                    option = page.locator(f'.lang-btn[data-lang-code="{language}"]')
                with page.expect_navigation(wait_until="domcontentloaded"):
                    if width < 768:
                        option.evaluate("(el) => el.click()")
                    else:
                        option.click()
                page.locator("#employeeCreateButton").wait_for(state="visible", timeout=15000)
                body_text = page.locator("body").inner_text()
                html = (
                    page.content()
                    .replace("&#x27;", "'")
                    .replace("&quot;", '"')
                    .replace("&amp;", "&")
                )
                for key in EMPLOYEE_TRANSLATION_KEYS:
                    expected = get_translation(key, language)
                    if expected not in body_text and expected not in html:
                        failures.append({"type": f"{language}-missing-copy", "selector": key, "numbers": expected})
                page.locator("#employeeCreateButton").click()
                result = page.evaluate(EMPLOYEE_MODAL_AUDIT)
                failures.extend(
                    {"type": f"{language}-{item['type']}", "selector": item["selector"], "numbers": item["numbers"]}
                    for item in result["failures"]
                )
                title = page.locator("#employee-create-title").inner_text().strip()
                subtitle = page.locator("#employee-create-subtitle").inner_text().strip()
                expected_title = get_translation("add_employee", language)
                expected_subtitle = get_translation("employee_create_subtitle", language)
                if title != expected_title:
                    failures.append({"type": f"{language}-modal-title", "selector": "#employee-create-title", "numbers": f"{title} != {expected_title}"})
                if subtitle != expected_subtitle:
                    failures.append({"type": f"{language}-modal-subtitle", "selector": "#employee-create-subtitle", "numbers": f"{subtitle} != {expected_subtitle}"})
                page.keyboard.press("Escape")
                page.wait_for_timeout(100)
                page.locator(".employee-action-btn--edit").first.click()
                edit_result = page.evaluate(EMPLOYEE_MODAL_AUDIT)
                failures.extend(
                    {"type": f"{language}-edit-{item['type']}", "selector": item["selector"], "numbers": item["numbers"]}
                    for item in edit_result["failures"]
                )
                edit_title = page.locator("#employee-edit-title").inner_text().strip()
                edit_subtitle = page.locator("#employee-edit-subtitle").inner_text().strip()
                expected_edit_title = get_translation("edit_employee", language)
                expected_edit_subtitle = get_translation("employee_edit_subtitle", language)
                if edit_title != expected_edit_title:
                    failures.append({"type": f"{language}-edit-modal-title", "selector": "#employee-edit-title", "numbers": f"{edit_title} != {expected_edit_title}"})
                if edit_subtitle != expected_edit_subtitle:
                    failures.append({"type": f"{language}-edit-modal-subtitle", "selector": "#employee-edit-subtitle", "numbers": f"{edit_subtitle} != {expected_edit_subtitle}"})
                page.keyboard.press("Escape")
                page.wait_for_timeout(100)
            except Exception as exc:
                failures.append({"type": f"{language}-language-check", "selector": "#employeeCreateButton", "numbers": str(exc)})

    return {
        "viewport": f"{width}x{height}",
        "rows": audit.get("rows", 0),
        "failures": failures,
        "console_errors": console_errors,
        "failed_requests": failed_requests,
        "screenshot": str(shot),
        "scrolled_screenshot": str(scrolled_shot),
        "modal_screenshot": str(modal_shot),
        "edit_modal_screenshot": str(edit_shot),
    }


def verify_inventory_viewport(page: Page, width: int, height: int) -> dict:
    console_errors: list[str] = []
    failed_requests: list[str] = []
    interaction_failures: list[dict] = []
    page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: console_errors.append(f"pageerror: {error}"))
    page.on("response", lambda response: failed_requests.append(f"{response.status} {response.url}") if response.status >= 400 else None)
    url = f"{BASE_URL}{INVENTORY_PATH}"
    page.goto(url, wait_until="domcontentloaded")
    login_if_needed(page)
    page.goto(url, wait_until="domcontentloaded")
    page.locator(".invt-header").wait_for(state="visible", timeout=15000)
    page.locator(".fp-panel").wait_for(state="visible", timeout=15000)
    page.wait_for_timeout(400)

    def add_failure(kind: str, selector: str, numbers: str) -> None:
        interaction_failures.append({"type": kind, "selector": selector, "numbers": numbers})

    try:
        if not page.locator("[data-fp-controls]").is_visible():
            page.locator("[data-fp-toggle]").click()
            page.wait_for_timeout(200)

        page.keyboard.press("Control+K")
        if not page.evaluate("() => document.activeElement && document.activeElement.matches('[data-fp-search]')"):
            add_failure("shortcut-not-focusing", "Ctrl+K", "search input not focused")

        # ---------- Custom dropdowns replace the native selects ----------
        for field_id, trigger_id in (
            ("fp-status-filter", "fp-status-trigger"),
            ("fp-category-filter", "fp-category-trigger"),
            ("fp-brand-filter", "fp-brand-trigger"),
        ):
            if not page.locator(f"#{trigger_id}").is_visible():
                add_failure("custom-select-trigger", f"#{trigger_id}", "trigger not visible")
            if page.locator(f"#{field_id}").get_attribute("aria-hidden") != "true":
                add_failure("custom-select-native", f"#{field_id}", "native select still exposed")

        page.locator("#fp-status-trigger").click()
        status_menu = page.locator("#fp-status-menu")
        if not status_menu.is_visible():
            add_failure("custom-select-open", "#fp-status-trigger", "menu not visible")
        if status_menu.locator(".custom-select-option").count() != page.locator("#fp-status-filter option").count():
            add_failure("custom-select-options", "#fp-status-menu", "menu options differ from native select")
        status_option = status_menu.locator('.custom-select-option[data-value="low_stock"]')
        if not status_option.count():
            add_failure("custom-select-option", "#fp-status-menu", "low_stock option missing")
        else:
            status_option.click()
            page.wait_for_timeout(150)
            native_status = page.locator("#fp-status-filter").input_value()
            if native_status != "low_stock":
                add_failure("custom-select-native-value", "#fp-status-filter", native_status)
            status_label = page.locator("#fp-status-value").inner_text().strip()
            if status_label != "Kam qolgan":
                add_failure("custom-select-label", "#fp-status-value", status_label)
        if status_menu.is_visible():
            add_failure("custom-select-close", "#fp-status-menu", "menu stayed open after choosing an option")

        with page.expect_navigation(wait_until="domcontentloaded"):
            page.locator(".fp-btn--primary").click()
        page.wait_for_timeout(350)
        if "status=low_stock" not in page.url:
            add_failure("apply-status", "Qo'llash", page.url)
        page.locator(".fp-panel.fp-custom-ready").wait_for(state="visible", timeout=15000)
        status_label = page.locator("#fp-status-value").inner_text().strip()
        if status_label != "Kam qolgan":
            add_failure("status-persist", "#fp-status-value", status_label)

        # Keyboard: ArrowDown opens the menu, Escape restores focus.
        page.locator("#fp-status-trigger").focus()
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(150)
        if not page.locator("#fp-status-menu").is_visible():
            add_failure("keyboard-open", "#fp-status-trigger", "ArrowDown did not open the menu")
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)
        if page.locator("#fp-status-menu").is_visible():
            add_failure("keyboard-close", "#fp-status-menu", "Escape did not close the menu")
        if not page.evaluate("() => document.activeElement && document.activeElement.id === 'fp-status-trigger'"):
            add_failure("keyboard-focus", "#fp-status-trigger", "focus not restored after Escape")

        with page.expect_navigation(wait_until="domcontentloaded"):
            page.locator(".fp-btn--outline").click()
        page.wait_for_timeout(350)
        if any(part in page.url for part in ("q=", "status=", "category=", "brand=")):
            add_failure("clear-all", "Tozalash", page.url)

        # ---------- Category dropdown applies and persists ----------
        page.locator(".fp-panel.fp-custom-ready").wait_for(state="visible", timeout=15000)
        page.locator("#fp-category-trigger").click()
        category_options = page.locator("#fp-category-menu .custom-select-option")
        if category_options.count() > 1:
            category_option = category_options.nth(1)
            category_value = category_option.get_attribute("data-value")
            category_label = category_option.inner_text().strip()
            category_option.click()
            page.wait_for_timeout(150)
            native_category = page.locator("#fp-category-filter").input_value()
            if native_category != category_value:
                add_failure("custom-select-native-value", "#fp-category-filter", native_category)
            selected_label = page.locator("#fp-category-value").inner_text().strip()
            if selected_label != category_label:
                add_failure("custom-select-label", "#fp-category-value", selected_label)
            with page.expect_navigation(wait_until="domcontentloaded"):
                page.locator(".fp-btn--primary").click()
            page.wait_for_timeout(350)
            if f"category={category_value}" not in page.url:
                add_failure("apply-category", "Kategoriya", page.url)
            page.locator(".fp-panel.fp-custom-ready").wait_for(state="visible", timeout=15000)
            selected_label = page.locator("#fp-category-value").inner_text().strip()
            if selected_label != category_label:
                add_failure("category-persist", "#fp-category-value", selected_label)
            with page.expect_navigation(wait_until="domcontentloaded"):
                page.locator(".fp-btn--outline").click()
            page.wait_for_timeout(300)

        product_name = page.locator(".table-pro__cell-main, .invt-card__name").first.inner_text().strip()
        search_term = product_name.split()[0] if product_name else "a"
        page.fill("[data-fp-search]", search_term)
        try:
            page.wait_for_url(lambda current: "q=" in current, wait_until="domcontentloaded", timeout=5000)
            page.wait_for_load_state("domcontentloaded")
        except Exception:
            pass
        if "q=" not in page.url:
            add_failure("search-debounce", "[data-fp-search]", page.url)
        # Clean up by URL: clicking the link while the debounced navigation is
        # still settling can race on slow mobile viewports.
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(300)

        page.locator("[data-fp-toggle]").click()
        if page.locator("[data-fp-controls]").is_visible():
            add_failure("toggle-close", ".fp-toggle", "controls still visible")
        stored = page.evaluate("() => localStorage.getItem('sklat-filter-panel-open')")
        if stored != "0":
            add_failure("toggle-state", ".fp-toggle", f"localStorage={stored}")
        page.reload(wait_until="domcontentloaded")
        page.locator(".fp-panel").wait_for(state="visible", timeout=15000)
        if page.locator("[data-fp-controls]").is_visible():
            add_failure("toggle-persist", ".fp-panel", "panel did not stay collapsed")
        page.locator("[data-fp-toggle]").click()
        page.wait_for_timeout(200)
        if not page.locator("[data-fp-controls]").is_visible():
            add_failure("toggle-open", ".fp-toggle", "controls not visible")

        # ---------- Progressive enhancement: the form works without JS ----------
        if width == INVENTORY_VIEWPORTS[0][0]:
            nojs_context = page.context.browser.new_context(
                viewport={"width": width, "height": height},
                java_script_enabled=False,
                storage_state=page.context.storage_state(),
            )
            try:
                nojs_page = nojs_context.new_page()
                nojs_page.goto(url, wait_until="domcontentloaded")
                nojs_page.locator(".fp-panel").wait_for(state="visible", timeout=15000)
                if not nojs_page.locator("#fp-category-filter").is_visible():
                    add_failure("nojs-native-select", "#fp-category-filter", "native select hidden without JS")
                if nojs_page.locator("#fp-category-trigger").is_visible():
                    add_failure("nojs-trigger", "#fp-category-trigger", "custom trigger visible without JS")
                nojs_category_count = nojs_page.locator("#fp-category-filter option").count()
                if nojs_category_count > 1:
                    nojs_value = nojs_page.locator("#fp-category-filter option").nth(1).get_attribute("value")
                    nojs_page.select_option("#fp-category-filter", nojs_value)
                    with nojs_page.expect_navigation(wait_until="domcontentloaded"):
                        nojs_page.locator(".fp-btn--primary").click()
                    if f"category={nojs_value}" not in nojs_page.url:
                        add_failure("nojs-apply-category", "no-JS", nojs_page.url)
            finally:
                nojs_context.close()
    except Exception as exc:
        add_failure("interaction-exception", "filter panel", str(exc))

    failures = page.evaluate(INVENTORY_AUDIT)
    failures["failures"].extend(interaction_failures)
    shot = SCREEN_DIR / f"inventory-{width}x{height}.png"
    page.screenshot(path=str(shot), full_page=True)
    menu_shot = SCREEN_DIR / f"inventory-custom-select-{width}x{height}.png"
    try:
        page.locator("#fp-category-trigger").click()
        page.wait_for_timeout(250)
        page.screenshot(path=str(menu_shot), full_page=False)
    except Exception as exc:
        failures["failures"].append({"type": "menu-screenshot", "selector": "#fp-category-trigger", "numbers": str(exc)})
    return {
        "viewport": f"{width}x{height}",
        "table_visible": failures.get("tableVisible"),
        "rows": failures.get("rows"),
        "cards": failures.get("cards"),
        "failures": failures["failures"],
        "console_errors": console_errors,
        "failed_requests": failed_requests,
        "screenshot": str(shot),
        "custom_select_screenshot": str(menu_shot),
    }


def verify_viewport(page: Page, width: int, height: int, exercise: bool) -> dict:
    console_errors: list[str] = []
    failed_requests: list[str] = []
    page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: console_errors.append(f"pageerror: {error}"))
    page.on("response", lambda response: failed_requests.append(f"{response.status} {response.url}") if response.status >= 400 else None)
    url = f"{BASE_URL}{POS_PATH}"
    if TERMINAL_ID:
        url += f"?terminal={TERMINAL_ID}"
    page.goto(url, wait_until="domcontentloaded")
    login_if_needed(page)
    page.goto(url, wait_until="domcontentloaded")
    page.locator("#product-grid:visible, #catalog-empty:visible, #catalog-skeleton:visible").first.wait_for(state="visible", timeout=15000)
    page.wait_for_timeout(800)
    all_failures = []
    screenshots = []
    def audit_state(name):
        failures = page.evaluate(STRICT_AUDIT)
        for failure in failures: failure['state'] = name
        all_failures.extend(failures)
        shot = SCREEN_DIR / f"pos-{width}x{height}-{name}.png"
        page.screenshot(path=str(shot), full_page=True)
        screenshots.append(str(shot))
    cards = page.locator(".pos-product-card").count()
    audit_state('grid-empty')
    page.locator(".pos-view-toggle[data-view='list']").click()
    page.wait_for_timeout(300)
    audit_state('list-empty')
    page.locator(".pos-view-toggle[data-view='grid']").click()
    for card in page.locator('.pos-product-card:not(.is-disabled)').all()[:3]: card.click()
    page.wait_for_timeout(500)
    audit_state('grid-cart3')
    page.locator(".pos-view-toggle[data-view='list']").click()
    page.wait_for_timeout(300)
    audit_state('list-cart3')
    page.locator(".pos-view-toggle[data-view='grid']").click()
    modal_actions = [
        ('payment', "#payment-modal", "button:has-text(\"To'lash\")"),
        ('credit', '#credit-modal', "button:has-text('Nasiyaga berish')"),
        ('customer', '#customer-modal', "button:has-text('Mijoz')"),
        ('more', '#header-menu-modal', '.pos-more-btn'),
        ('low-stock', '#low-stock-modal', "button:has-text('Kam qoldi')"),
    ]
    for name, modal, trigger in modal_actions:
        try:
            page.locator(trigger).first.click()
            page.wait_for_timeout(250)
            if not page.locator(f'{modal}.active').count(): all_failures.append({'state':name,'type':'modal-not-open','selector':modal,'numbers':'not active'})
            audit_state(name)
            page.locator(f'{modal} .pos-modal-close').first.click()
        except Exception as exc:
            all_failures.append({'state':name,'type':'modal-exception','selector':modal,'numbers':str(exc)})
    return {'viewport': f'{width}x{height}', 'product_cards': cards, 'console_errors': console_errors, 'failed_requests': failed_requests, 'failures': all_failures, 'exercise_error': '', 'screenshot': ', '.join(screenshots)}


DEBT_PATH = os.environ.get("SKLAT_DEBT_PATH", "/finance/customer-debts/")
DEBT_VIEWPORTS = ((1280, 720), (1024, 768), (390, 844))


DEBT_AUDIT = r"""() => {
    const root = document.querySelector('#main-content') || document;
    const visible = (n) => { const s=getComputedStyle(n), b=n.getBoundingClientRect(); return s.display!=='none' && s.visibility!=='hidden' && Number(s.opacity)!==0 && b.width>0 && b.height>0; };
    const label = (n) => n.getAttribute('aria-label') || n.innerText?.trim().slice(0,60) || n.tagName.toLowerCase();
    const failures = [];
    const add = (t,s,n) => failures.push({type:t,selector:s,numbers:n});
    if (document.documentElement.scrollWidth > innerWidth + 1) add('page-horizontal-overflow','html',`scrollWidth=${document.documentElement.scrollWidth}, width=${innerWidth}`);
    const interactive = [...root.querySelectorAll('a,button,input,select')].filter(visible);
    const inTableScroll = (n) => !!(n.closest && n.closest('.cdl-table-wrap'));
    for (const node of interactive) {
        if (inTableScroll(node)) continue;
        const box = node.getBoundingClientRect();
        if (box.left < -1 || box.right > innerWidth + 1) add('viewport-boundary', label(node), `left=${box.left.toFixed(1)}, right=${box.right.toFixed(1)}, width=${innerWidth}`);
    }
    const isParent = (a,b)=>a.contains(b)||b.contains(a);
    for (let i=0;i<interactive.length;i++) for (let j=i+1;j<interactive.length;j++) {
        const a=interactive[i], b=interactive[j]; if (isParent(a,b)) continue;
        if (inTableScroll(a) || inTableScroll(b)) continue;
        const ar=a.getBoundingClientRect(), br=b.getBoundingClientRect();
        const w=Math.min(ar.right,br.right)-Math.max(ar.left,br.left), h=Math.min(ar.bottom,br.bottom)-Math.max(ar.top,br.top);
        if (w>2 && h>2) add('interactive-intersection', `${label(a)} <> ${label(b)}`, `intersection=${w.toFixed(1)}x${h.toFixed(1)}`);
    }
    for (const node of [...root.querySelectorAll('h1,h2,h3,p,span,td,th,a,button,label,.cdl-stat__value,.cdl-kv__value')].filter(visible)) {
        if (node.closest('[data-allow-truncate]')) continue;
        if (node.scrollWidth > node.clientWidth + 1) add('text-clipping', label(node), `scrollWidth=${node.scrollWidth}, clientWidth=${node.clientWidth}`);
        if (/\bUZS\b|\d,\d{3}(?:,\d{3})*/.test(node.innerText || '')) add('money-format', label(node), node.innerText.trim().slice(0,100));
    }
    const table = root.querySelector('.cdl-table-wrap');
    const mobile = root.querySelector('.cdl-mobile');
    const empty = root.querySelector('.cdl-empty');
    if (table && visible(table) && !empty) {
        const t = root.querySelector('.cdl-table');
        if (t && t.scrollWidth > t.clientWidth + 1) add('table-scroll-expected','table','ok'); // table-wrap scroll is allowed
    }
    if (innerWidth <= 768) {
        if (table && visible(table)) add('mobile-table-visible','.cdl-table-wrap','table should be hidden on mobile');
        if (mobile && !visible(mobile) && !empty) add('mobile-cards-hidden','.cdl-mobile','cards should be visible on mobile');
    }
    if (!root.querySelector('.cdl-stat')) add('missing-stats','.cdl-stats','no stats');
    if (!root.querySelector('.cdl-filter__form')) add('missing-filter','.cdl-filter__form','no filter');
    return {failures, cards: [...root.querySelectorAll('.cdl-card')].filter(visible).length, rows: root.querySelectorAll('.cdl-table tbody tr').length, hasEmpty: !!empty};
}"""


def verify_debt_viewport(page: Page, width: int, height: int) -> dict:
    console_errors: list[str] = []
    failed_requests: list[str] = []
    page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: console_errors.append(f"pageerror: {error}"))
    page.on("response", lambda response: failed_requests.append(f"{response.status} {response.url}") if response.status >= 400 else None)
    url = f"{BASE_URL}{DEBT_PATH}"
    page.goto(url, wait_until="domcontentloaded")
    login_if_needed(page)
    page.goto(url, wait_until="domcontentloaded")
    page.locator(".cdl-page").wait_for(state="visible", timeout=15000)
    page.wait_for_timeout(400)
    failures = page.evaluate(DEBT_AUDIT)
    # filter out expected table scroll
    failures["failures"] = [f for f in failures["failures"] if f.get("type") != "table-scroll-expected"]
    shot = SCREEN_DIR / f"customer-debts-{width}x{height}.png"
    page.screenshot(path=str(shot), full_page=True)
    return {
        "viewport": f"{width}x{height}",
        "rows": failures.get("rows", 0),
        "cards": failures.get("cards", 0),
        "has_empty": failures.get("hasEmpty", False),
        "failures": failures["failures"],
        "console_errors": console_errors,
        "failed_requests": failed_requests,
        "screenshot": str(shot),
    }


TXN_PATH = os.environ.get("SKLAT_TXN_PATH", "/finance/transactions/")
TXN_VIEWPORTS = ((1280, 720), (1024, 768), (390, 844))


TXN_AUDIT = r"""() => {
    const root = document.querySelector('#main-content') || document;
    const visible = (n) => { const s=getComputedStyle(n), b=n.getBoundingClientRect(); return s.display!=='none' && s.visibility!=='hidden' && Number(s.opacity)!==0 && b.width>0 && b.height>0; };
    const label = (n) => n.getAttribute('aria-label') || n.innerText?.trim().slice(0,60) || n.tagName.toLowerCase();
    const inTable = (n) => !!(n.closest && n.closest('.txn-table-wrap'));
    const failures = [];
    const add = (t,s,n) => failures.push({type:t,selector:s,numbers:n});
    if (document.documentElement.scrollWidth > innerWidth + 1) add('page-horizontal-overflow','html',`scrollWidth=${document.documentElement.scrollWidth}, width=${innerWidth}`);
    const interactive = [...root.querySelectorAll('a,button,input,select,textarea')].filter(n => visible(n) && !inTable(n));
    for (const node of interactive) {
        const box = node.getBoundingClientRect();
        if (box.left < -1 || box.right > innerWidth + 1) add('viewport-boundary', label(node), `left=${box.left.toFixed(1)}, right=${box.right.toFixed(1)}, width=${innerWidth}`);
    }
    const isParent = (a,b)=>a.contains(b)||b.contains(a);
    for (let i=0;i<interactive.length;i++) for (let j=i+1;j<interactive.length;j++) {
        const a=interactive[i], b=interactive[j]; if (isParent(a,b)) continue;
        const ar=a.getBoundingClientRect(), br=b.getBoundingClientRect();
        const w=Math.min(ar.right,br.right)-Math.max(ar.left,br.left), h=Math.min(ar.bottom,br.bottom)-Math.max(ar.top,br.top);
        if (w>2 && h>2) add('interactive-intersection', `${label(a)} <> ${label(b)}`, `intersection=${w.toFixed(1)}x${h.toFixed(1)}`);
    }
    for (const node of [...root.querySelectorAll('h1,h2,h3,p,span,th,td,label,button,a')].filter(n => visible(n) && !inTable(n))) {
        if (node.closest('[data-allow-truncate]') || node.closest('.txn-desc-cell')) continue;
        if (node.scrollWidth > node.clientWidth + 1) add('text-clipping', label(node), `scrollWidth=${node.scrollWidth}, clientWidth=${node.clientWidth}`);
    }
    for (const node of [...root.querySelectorAll('.txn-amount-cell')].filter(visible)) {
        const text = node.innerText.trim();
        if (!/^\d{1,3}( \d{3})* so'm$/.test(text)) add('money-format', label(node), text.slice(0,80));
    }
    for (const node of [...root.querySelectorAll('.txn-table tbody tr')].filter(tr => !tr.querySelector('.empty-state')).map(tr => tr.querySelector('td')).filter(n => n && visible(n))) {
        if (!/^\d{2}\/\d{2}\/\d{4}$/.test(node.innerText.trim())) add('date-format', label(node), node.innerText.trim());
    }
    const luminance = (color) => {
        const m = color.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        if (!m) return 255;
        return 0.2126*Number(m[1]) + 0.7152*Number(m[2]) + 0.0722*Number(m[3]);
    };
    for (const node of [...root.querySelectorAll('.txn-filter-card input, .txn-filter-card select')].filter(visible)) {
        if (luminance(getComputedStyle(node).backgroundColor) > 200) add('light-input', label(node), getComputedStyle(node).backgroundColor);
    }
    if (!root.querySelector('.txn-page-title')) add('missing-title','.txn-page-title','not found');
    if (!root.querySelector('#openTransactionModal')) add('missing-cta','#openTransactionModal','not found');
    if (!root.querySelector('.txn-filter-form')) add('missing-filter','.txn-filter-form','not found');
    const wrap = root.querySelector('.txn-table-wrap');
    if (!wrap) add('missing-table','.txn-table-wrap','not found');
    else { const s = getComputedStyle(wrap); if (s.overflowX !== 'auto' && s.overflowX !== 'scroll') add('table-overflow-mode','.txn-table-wrap', s.overflowX); }
    const rows = root.querySelectorAll('.txn-table tbody tr').length;
    if (rows && !root.querySelector('th.txn-col-actions')) add('missing-actions','th.txn-col-actions','not found');
    return {failures, rows, empty: !!root.querySelector('.empty-state')};
}"""


MODAL_AUDIT = r"""() => {
    const modal = document.querySelector('.txn-modal.is-open');
    const failures = [];
    const add = (t,s,n) => failures.push({type:t,selector:s,numbers:n});
    if (!modal) { add('modal-not-open','.txn-modal','no open modal'); return {failures}; }
    if (getComputedStyle(modal).zIndex !== '999') add('modal-z-index','.txn-modal', getComputedStyle(modal).zIndex);
    const backdrop = modal.querySelector('.txn-modal__backdrop');
    if (!backdrop) add('modal-backdrop','.txn-modal__backdrop','missing');
    else {
        const s = getComputedStyle(backdrop);
        if (s.backgroundColor !== 'rgba(2, 6, 23, 0.72)') add('modal-backdrop-color','.txn-modal__backdrop', s.backgroundColor);
        if (!/blur\(4px\)/.test(s.backdropFilter || s.webkitBackdropFilter || '')) add('modal-backdrop-blur','.txn-modal__backdrop', s.backdropFilter || s.webkitBackdropFilter);
    }
    const dialog = modal.querySelector('.txn-modal__dialog');
    if (!dialog) add('modal-dialog','.txn-modal__dialog','missing');
    else {
        const s = getComputedStyle(dialog);
        if (s.animationName !== 'none') add('modal-animation','.txn-modal__dialog', s.animationName);
        const b = dialog.getBoundingClientRect();
        if (b.top < -1 || b.bottom > innerHeight + 1 || b.left < -1 || b.right > innerWidth + 1) add('modal-boundary','.txn-modal__dialog', `top=${b.top.toFixed(1)}, bottom=${b.bottom.toFixed(1)}, left=${b.left.toFixed(1)}, right=${b.right.toFixed(1)}`);
        const date = dialog.querySelector('input[name="date"]');
        if (date && !/^\d{2}\/\d{2}\/\d{4}$/.test(date.value)) add('modal-date-format','input[name="date"]', date.value);
        const datePlaceholder = date ? date.getAttribute('placeholder') : '';
        if (datePlaceholder !== 'dd/mm/yyyy') add('modal-date-placeholder','input[name="date"]', datePlaceholder);
        const luminance = (color) => { const m = color.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/); if (!m) return 255; return 0.2126*Number(m[1]) + 0.7152*Number(m[2]) + 0.0722*Number(m[3]); };
        for (const node of dialog.querySelectorAll('.input-pro, .select-pro')) {
            if (luminance(getComputedStyle(node).backgroundColor) > 200) add('light-input', node.name || node.id, getComputedStyle(node).backgroundColor);
        }
    }
    return {failures};
}"""


def verify_transactions_viewport(page: Page, width: int, height: int) -> dict:
    console_errors: list[str] = []
    failed_requests: list[str] = []
    interaction_failures: list[dict] = []
    page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: console_errors.append(f"pageerror: {error}"))
    page.on("response", lambda response: failed_requests.append(f"{response.status} {response.url}") if response.status >= 400 else None)
    url = f"{BASE_URL}{TXN_PATH}"
    page.goto(url, wait_until="domcontentloaded")
    login_if_needed(page)
    page.goto(url, wait_until="domcontentloaded")
    page.locator(".txn-page-title").wait_for(state="visible", timeout=15000)
    page.locator(".txn-filter-form").wait_for(state="visible", timeout=15000)
    page.wait_for_timeout(350)

    def add_failure(kind: str, selector: str, numbers: str) -> None:
        interaction_failures.append({"type": kind, "selector": selector, "numbers": numbers})

    try:
        page.locator("#openTransactionModal").click()
        page.locator(".txn-modal.is-open .txn-modal__dialog").wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(150)
        modal_result = page.evaluate(MODAL_AUDIT)
        interaction_failures.extend(modal_result["failures"])
        modal_shot = SCREEN_DIR / f"transactions-modal-{width}x{height}.png"
        page.screenshot(path=str(modal_shot), full_page=False)
        page.locator("#closeTransactionModal").click()
        page.wait_for_timeout(150)
        if page.locator(".txn-modal.is-open").count():
            add_failure("modal-close", "#closeTransactionModal", "modal stayed open")

        edit_btn = page.locator("[data-txn-edit]").first
        if edit_btn.count():
            edit_btn.scroll_into_view_if_needed()
            edit_btn.click()
            page.locator(".txn-modal.is-open .txn-modal__dialog").wait_for(state="visible", timeout=5000)
            page.wait_for_timeout(150)
            action = page.locator("#transactionForm").get_attribute("action") or ""
            if "/update/" not in action:
                add_failure("edit-action", "#transactionForm", action)
            modal_result = page.evaluate(MODAL_AUDIT)
            interaction_failures.extend(modal_result["failures"])
            page.locator("#closeTransactionModal").click()
            page.wait_for_timeout(150)
    except Exception as exc:
        add_failure("interaction-exception", "transaction page", str(exc))

    audit = page.evaluate(TXN_AUDIT)
    audit["failures"].extend(interaction_failures)
    shot = SCREEN_DIR / f"transactions-{width}x{height}.png"
    page.screenshot(path=str(shot), full_page=True)
    return {
        "viewport": f"{width}x{height}",
        "rows": audit.get("rows", 0),
        "empty": audit.get("empty", False),
        "failures": audit["failures"],
        "console_errors": console_errors,
        "failed_requests": failed_requests,
        "screenshot": str(shot),
        "modal_screenshot": str(SCREEN_DIR / f"transactions-modal-{width}x{height}.png"),
    }


ACCOUNTS_PATH = os.environ.get("SKLAT_ACCOUNTS_PATH", "/finance/accounts/")
ACCOUNTS_VIEWPORTS = ((1280, 720), (1024, 768), (390, 844))


ACCOUNTS_AUDIT = r"""() => {
    const root = document.querySelector('#main-content') || document;
    const visible = (n) => { const s=getComputedStyle(n), b=n.getBoundingClientRect(); return s.display!=='none' && s.visibility!=='hidden' && Number(s.opacity)!==0 && b.width>0 && b.height>0; };
    const label = (n) => n.getAttribute('aria-label') || n.innerText?.trim().slice(0,60) || n.tagName.toLowerCase();
    const inTable = (n) => !!(n.closest && n.closest('.acc-table-wrap'));
    const failures = [];
    const add = (t,s,n) => failures.push({type:t,selector:s,numbers:n});
    const moneyRe = /^-?\d{1,3}( \d{3})* so'm$/;
    if (document.documentElement.scrollWidth > innerWidth + 1) add('page-horizontal-overflow','html',`scrollWidth=${document.documentElement.scrollWidth}, width=${innerWidth}`);
    const interactive = [...root.querySelectorAll('a,button,input,select,textarea')].filter(n => visible(n) && !inTable(n));
    for (const node of interactive) {
        const box = node.getBoundingClientRect();
        if (box.left < -1 || box.right > innerWidth + 1) add('viewport-boundary', label(node), `left=${box.left.toFixed(1)}, right=${box.right.toFixed(1)}, width=${innerWidth}`);
    }
    const isParent = (a,b)=>a.contains(b)||b.contains(a);
    for (let i=0;i<interactive.length;i++) for (let j=i+1;j<interactive.length;j++) {
        const a=interactive[i], b=interactive[j]; if (isParent(a,b)) continue;
        const ar=a.getBoundingClientRect(), br=b.getBoundingClientRect();
        const w=Math.min(ar.right,br.right)-Math.max(ar.left,br.left), h=Math.min(ar.bottom,br.bottom)-Math.max(ar.top,br.top);
        if (w>2 && h>2) add('interactive-intersection', `${label(a)} <> ${label(b)}`, `intersection=${w.toFixed(1)}x${h.toFixed(1)}`);
    }
    for (const node of [...root.querySelectorAll('h1,h2,h3,p,span,th,td,label,button,a')].filter(n => visible(n) && !inTable(n))) {
        if (node.closest('[data-allow-truncate]')) continue;
        if (node.scrollWidth > node.clientWidth + 1) add('text-clipping', label(node), `scrollWidth=${node.scrollWidth}, clientWidth=${node.clientWidth}`);
    }
    if ((root.innerText || '').includes('$')) add('dollar-placeholder','root','raw $ found');
    for (const node of [...root.querySelectorAll('.acc-summary-balance, .acc-balance')].filter(visible)) {
        const text = node.innerText.trim();
        if (text && !moneyRe.test(text)) add('money-format', label(node), text.slice(0,80));
        const style = getComputedStyle(node);
        if (style.fontVariantNumeric !== 'tabular-nums') add('tabular-nums', label(node), style.fontVariantNumeric);
    }
    const wrap = root.querySelector('.acc-table-wrap');
    if (wrap) { const s = getComputedStyle(wrap); if (s.overflowX !== 'auto' && s.overflowX !== 'scroll') add('table-overflow-mode','.acc-table-wrap', s.overflowX); }
    const rows = root.querySelectorAll('.acc-table tbody tr').length;
    const hasTable = !!root.querySelector('.acc-table');
    if (hasTable && rows && !root.querySelector('th.acc-col-actions')) add('missing-actions','th.acc-col-actions','not found');
    if (!root.querySelector('.acc-page-header .page-title')) add('missing-title','.acc-page-header .page-title','not found');
    if (!root.querySelector('#accCreateBtn')) add('missing-create','#accCreateBtn','not found');
    if (!root.querySelector('#accTransferBtn')) add('missing-transfer','#accTransferBtn','not found');
    if (!root.querySelector('.acc-summary-grid')) add('missing-summary','.acc-summary-grid','not found');
    return {failures, rows, hasTable, empty: !!root.querySelector('.acc-empty-state')};
}"""


ACC_MODAL_AUDIT = r"""() => {
    const modal = document.querySelector('.acc-modal.is-open');
    const failures = [];
    const add = (t,s,n) => failures.push({type:t,selector:s,numbers:n});
    if (!modal) { add('modal-not-open','.acc-modal','no open modal'); return {failures}; }
    if (getComputedStyle(modal).zIndex !== '999') add('modal-z-index','.acc-modal', getComputedStyle(modal).zIndex);
    const backdrop = modal.querySelector('.acc-modal__backdrop');
    if (!backdrop) add('modal-backdrop','.acc-modal__backdrop','missing');
    else {
        const s = getComputedStyle(backdrop);
        if (s.backgroundColor !== 'rgba(2, 6, 23, 0.72)') add('modal-backdrop-color','.acc-modal__backdrop', s.backgroundColor);
        if (!/blur\(4px\)/.test(s.backdropFilter || s.webkitBackdropFilter || '')) add('modal-backdrop-blur','.acc-modal__backdrop', s.backdropFilter || s.webkitBackdropFilter);
    }
    const dialog = modal.querySelector('.acc-modal__dialog');
    if (!dialog) add('modal-dialog','.acc-modal__dialog','missing');
    else {
        const s = getComputedStyle(dialog);
        if (s.animationName !== 'none') add('modal-animation','.acc-modal__dialog', s.animationName);
        const b = dialog.getBoundingClientRect();
        if (b.top < -1 || b.bottom > innerHeight + 1 || b.left < -1 || b.right > innerWidth + 1) add('modal-boundary','.acc-modal__dialog', `top=${b.top.toFixed(1)}, bottom=${b.bottom.toFixed(1)}, left=${b.left.toFixed(1)}, right=${b.right.toFixed(1)}`);
        const luminance = (color) => { const m = color.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/); if (!m) return 255; return 0.2126*Number(m[1]) + 0.7152*Number(m[2]) + 0.0722*Number(m[3]); };
        for (const node of dialog.querySelectorAll('.input-pro')) {
            if (luminance(getComputedStyle(node).backgroundColor) > 200) add('light-input', node.name || node.id, getComputedStyle(node).backgroundColor);
        }
    }
    return {failures};
}"""


def verify_accounts_viewport(page: Page, width: int, height: int) -> dict:
    console_errors: list[str] = []
    failed_requests: list[str] = []
    interaction_failures: list[dict] = []
    page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: console_errors.append(f"pageerror: {error}"))
    page.on("response", lambda response: failed_requests.append(f"{response.status} {response.url}") if response.status >= 400 else None)
    url = f"{BASE_URL}{ACCOUNTS_PATH}"
    page.goto(url, wait_until="domcontentloaded")
    login_if_needed(page)
    page.goto(url, wait_until="domcontentloaded")
    page.locator(".acc-page-header").wait_for(state="visible", timeout=15000)
    page.wait_for_timeout(350)

    def add_failure(kind: str, selector: str, numbers: str) -> None:
        interaction_failures.append({"type": kind, "selector": selector, "numbers": numbers})

    try:
        page.locator("#accCreateBtn").click()
        page.locator(".acc-modal.is-open .acc-modal__dialog").wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(120)
        interaction_failures.extend(page.evaluate(ACC_MODAL_AUDIT)["failures"])
        page.screenshot(path=str(SCREEN_DIR / f"accounts-modal-{width}x{height}.png"), full_page=False)
        page.locator("#accAccountModal .acc-modal__close").click()
        page.wait_for_timeout(120)
        if page.locator("#accAccountModal.is-open").count():
            add_failure("modal-close", "#accAccountModal", "modal stayed open")
    except Exception as exc:
        add_failure("interaction-exception", "accounts create modal", str(exc))

    try:
        page.locator("#accTransferBtn").click()
        page.locator("#accTransferModal.is-open .acc-modal__dialog").wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(120)
        interaction_failures.extend(page.evaluate(ACC_MODAL_AUDIT)["failures"])
        page.screenshot(path=str(SCREEN_DIR / f"accounts-transfer-{width}x{height}.png"), full_page=False)
        page.locator("#accTransferModal .acc-modal__close").click()
        page.wait_for_timeout(120)
        if page.locator("#accTransferModal.is-open").count():
            add_failure("modal-close", "#accTransferModal", "modal stayed open")
    except Exception as exc:
        add_failure("interaction-exception", "accounts transfer modal", str(exc))

    audit = page.evaluate(ACCOUNTS_AUDIT)
    audit["failures"].extend(interaction_failures)
    shot = SCREEN_DIR / f"accounts-{width}x{height}.png"
    page.screenshot(path=str(shot), full_page=True)
    return {
        "viewport": f"{width}x{height}",
        "rows": audit.get("rows", 0),
        "has_table": audit.get("hasTable", False),
        "empty": audit.get("empty", False),
        "failures": audit["failures"],
        "console_errors": console_errors,
        "failed_requests": failed_requests,
        "screenshot": str(shot),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Strict Playwright UI verification")
    parser.add_argument("--inventory-only", action="store_true", help="Skip the POS workspace checks")
    parser.add_argument("--debt-only", action="store_true", help="Check customer debt page only")
    parser.add_argument("--transactions-only", action="store_true", help="Check finance transactions page only")
    parser.add_argument("--accounts-only", action="store_true", help="Check finance accounts page only")
    parser.add_argument("--employees-only", action="store_true", help="Check employees page only")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    SCREEN_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    inventory_results = []
    debt_results = []
    txn_results = []
    account_results = []
    employee_results = []
    other_only = (args.inventory_only, args.debt_only, args.transactions_only, args.accounts_only, args.employees_only)
    run_pos = not any(other_only)
    run_inventory = not any((args.debt_only, args.transactions_only, args.accounts_only, args.employees_only))
    run_debt = args.debt_only or not any((args.inventory_only, args.transactions_only, args.accounts_only, args.employees_only))
    run_txn = args.transactions_only or not any((args.inventory_only, args.debt_only, args.accounts_only, args.employees_only))
    run_accounts = args.accounts_only or not any((args.inventory_only, args.debt_only, args.transactions_only, args.employees_only))
    run_employees = args.employees_only or not any(other_only[:-1])
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=CHROMIUM_EXECUTABLE or None)
        if run_pos:
            for index, (width, height) in enumerate(VIEWPORTS):
                context = browser.new_context(viewport={'width': width, 'height': height})
                page = context.new_page()
                try:
                    results.append(verify_viewport(page, width, height, exercise=index == 0))
                except Exception as exc:
                    results.append({'viewport': f'{width}x{height}', 'product_cards': 0, 'console_errors': [str(exc)], 'failed_requests': [], 'failures': [{'type':'verifier-exception', 'selector':'page', 'numbers':str(exc)}], 'exercise_error':'', 'screenshot':''})
                page.close()
                context.close()
        if run_inventory and not args.transactions_only and not args.accounts_only and not args.employees_only:
            for width, height in INVENTORY_VIEWPORTS:
                context = browser.new_context(viewport={'width': width, 'height': height})
                page = context.new_page()
                try:
                    inventory_results.append(verify_inventory_viewport(page, width, height))
                except Exception as exc:
                    inventory_results.append({'viewport': f'{width}x{height}', 'table_visible': False, 'rows': 0, 'cards': 0, 'console_errors': [str(exc)], 'failed_requests': [], 'failures': [{'type':'verifier-exception', 'selector':'page', 'numbers':str(exc)}], 'screenshot':''})
                page.close()
                context.close()
        if run_debt and not args.transactions_only and not args.accounts_only and not args.employees_only:
            for width, height in DEBT_VIEWPORTS:
                context = browser.new_context(viewport={'width': width, 'height': height})
                page = context.new_page()
                try:
                    debt_results.append(verify_debt_viewport(page, width, height))
                except Exception as exc:
                    debt_results.append({'viewport': f'{width}x{height}', 'rows': 0, 'cards': 0, 'has_empty': False, 'console_errors': [str(exc)], 'failed_requests': [], 'failures': [{'type':'verifier-exception', 'selector':'page', 'numbers':str(exc)}], 'screenshot':''})
                page.close()
                context.close()
        if run_txn and not args.employees_only:
            for width, height in TXN_VIEWPORTS:
                context = browser.new_context(viewport={'width': width, 'height': height})
                page = context.new_page()
                try:
                    txn_results.append(verify_transactions_viewport(page, width, height))
                except Exception as exc:
                    txn_results.append({'viewport': f'{width}x{height}', 'rows': 0, 'empty': False, 'console_errors': [str(exc)], 'failed_requests': [], 'failures': [{'type':'verifier-exception', 'selector':'page', 'numbers':str(exc)}], 'screenshot':'', 'modal_screenshot':''})
                page.close()
                context.close()
        if run_accounts and not args.employees_only:
            for width, height in ACCOUNTS_VIEWPORTS:
                context = browser.new_context(viewport={'width': width, 'height': height})
                page = context.new_page()
                try:
                    account_results.append(verify_accounts_viewport(page, width, height))
                except Exception as exc:
                    account_results.append({'viewport': f'{width}x{height}', 'rows': 0, 'has_table': False, 'empty': False, 'console_errors': [str(exc)], 'failed_requests': [], 'failures': [{'type':'verifier-exception', 'selector':'page', 'numbers':str(exc)}], 'screenshot':''})
                page.close()
                context.close()
        if run_employees:
            for width, height in EMPLOYEE_VIEWPORTS:
                context = browser.new_context(viewport={'width': width, 'height': height})
                page = context.new_page()
                try:
                    employee_results.append(verify_employees_viewport(page, width, height))
                except Exception as exc:
                    employee_results.append({'viewport': f'{width}x{height}', 'rows': 0, 'console_errors': [str(exc)], 'failed_requests': [], 'failures': [{'type':'verifier-exception', 'selector':'page', 'numbers':str(exc)}], 'screenshot':'', 'modal_screenshot':''})
                page.close()
                context.close()
        browser.close()
    failed = False
    for result in results:
        print(f"\n[{result['viewport']}] cards={result['product_cards']} screenshot={result['screenshot']}")
        for failure in result['failures']:
            print(f"FAIL | {result['viewport']} | {failure['type']} | {failure['selector']} | {failure['numbers']}")
        for error in result['console_errors']:
            print(f"FAIL | {result['viewport']} | console | page | {error}")
        for response in result['failed_requests']:
            print(f"FAIL | {result['viewport']} | http | page | {response}")
        if result['exercise_error']:
            print(f"FAIL | {result['viewport']} | exercise | page | {result['exercise_error']}")
        failed |= bool(result['failures'] or result['console_errors'] or result['failed_requests'] or result['exercise_error'])
    for result in inventory_results:
        print(f"\n[inventory {result['viewport']}] table={result['table_visible']} rows={result['rows']} cards={result['cards']} screenshot={result['screenshot']} custom_select={result.get('custom_select_screenshot', '')}")
        for failure in result['failures']:
            print(f"FAIL | inventory {result['viewport']} | {failure['type']} | {failure['selector']} | {failure['numbers']}")
        for error in result['console_errors']:
            print(f"FAIL | inventory {result['viewport']} | console | page | {error}")
        for response in result['failed_requests']:
            print(f"FAIL | inventory {result['viewport']} | http | page | {response}")
        failed |= bool(result['failures'] or result['console_errors'] or result['failed_requests'])
    for result in debt_results:
        print(f"\n[customer-debts {result['viewport']}] rows={result['rows']} cards={result['cards']} empty={result['has_empty']} screenshot={result['screenshot']}")
        for failure in result['failures']:
            print(f"FAIL | customer-debts {result['viewport']} | {failure['type']} | {failure['selector']} | {failure['numbers']}")
        for error in result['console_errors']:
            print(f"FAIL | customer-debts {result['viewport']} | console | page | {error}")
        for response in result['failed_requests']:
            print(f"FAIL | customer-debts {result['viewport']} | http | page | {response}")
        failed |= bool(result['failures'] or result['console_errors'] or result['failed_requests'])
    for result in txn_results:
        print(f"\n[transactions {result['viewport']}] rows={result['rows']} empty={result['empty']} screenshot={result['screenshot']} modal={result.get('modal_screenshot', '')}")
        for failure in result['failures']:
            print(f"FAIL | transactions {result['viewport']} | {failure['type']} | {failure['selector']} | {failure['numbers']}")
        for error in result['console_errors']:
            print(f"FAIL | transactions {result['viewport']} | console | page | {error}")
        for response in result['failed_requests']:
            print(f"FAIL | transactions {result['viewport']} | http | page | {response}")
        failed |= bool(result['failures'] or result['console_errors'] or result['failed_requests'])
    for result in account_results:
        print(f"\n[accounts {result['viewport']}] rows={result['rows']} table={result.get('has_table', False)} empty={result.get('empty', False)} screenshot={result['screenshot']}")
        for failure in result['failures']:
            print(f"FAIL | accounts {result['viewport']} | {failure['type']} | {failure['selector']} | {failure['numbers']}")
        for error in result['console_errors']:
            print(f"FAIL | accounts {result['viewport']} | console | page | {error}")
        for response in result['failed_requests']:
            print(f"FAIL | accounts {result['viewport']} | http | page | {response}")
        failed |= bool(result['failures'] or result['console_errors'] or result['failed_requests'])
    for result in employee_results:
        print(f"\n[employees {result['viewport']}] rows={result['rows']} screenshot={result['screenshot']} scrolled={result.get('scrolled_screenshot', '')} modal={result.get('modal_screenshot', '')} edit_modal={result.get('edit_modal_screenshot', '')}")
        for failure in result['failures']:
            print(f"FAIL | employees {result['viewport']} | {failure['type']} | {failure['selector']} | {failure['numbers']}")
        for error in result['console_errors']:
            print(f"FAIL | employees {result['viewport']} | console | page | {error}")
        for response in result['failed_requests']:
            print(f"FAIL | employees {result['viewport']} | http | page | {response}")
        failed |= bool(result['failures'] or result['console_errors'] or result['failed_requests'])
    return 1 if failed else 0



if __name__ == '__main__':
    sys.exit(main())
