// Перевод ошибок API по стабильному `error.code` (для неизвестных кодов — общий текст).

import { useI18n } from 'vue-i18n'
import { ApiError } from '@/api/client'
import { tk } from '@/i18n'
import { ERROR_KEYS, REQUEST_ERROR_KEYS, RUN_FAILURE_KEYS, VALIDATION_TYPE_KEYS, VERIFICATION_REASON_KEYS } from '@/i18n/labels'

export interface FieldError {
  text: string
  /** Пояснение сервера (на английском) — показываем приглушённо, когда тип ошибки общий. */
  detail?: string
}

function reason(details: unknown): string | null {
  if (typeof details === 'object' && details !== null && 'reason' in details) {
    return String((details as { reason: unknown }).reason)
  }
  return null
}

/** Фразы про поля шага сценария для ошибок проверки с сервера. */
const STEP_FIELD_KEYS: Record<string, string> = {
  name: tk('editor.fieldErrors.name'),
  path: tk('editor.fieldErrors.path'),
  headers: tk('editor.fieldErrors.headers'),
  body: tk('editor.fieldErrors.body'),
  expected_status: tk('editor.fieldErrors.expected_status'),
  assert_contains: tk('editor.fieldErrors.assert_contains'),
  extract: tk('editor.fieldErrors.extract'),
  think_ms: tk('editor.fieldErrors.think_ms'),
  method: tk('editor.fieldErrors.method'),
}

/** Секунды в виде «0:42». */
export function clock(totalSec: number): string {
  const sec = Math.max(0, Math.ceil(totalSec))
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`
}

export function useErrorText() {
  const { t } = useI18n()

  /** Текст ошибки для пользователя на текущем языке. */
  function errorText(err: unknown): string {
    if (!(err instanceof ApiError)) return t('errors.unknown')
    if (err.status === 429 && !ERROR_KEYS[err.code]) {
      return err.retryAfter !== null ? t('errors.rate_limited_wait', { time: clock(err.retryAfter) }) : t('errors.rate_limited')
    }
    if (err.code === 'verification_failed') {
      const key = VERIFICATION_REASON_KEYS[reason(err.details) ?? '']
      if (key) return t(key)
    }
    const key = ERROR_KEYS[err.code]
    if (!key) return t('errors.unknown')
    const wait = err.retryAfter
    if (err.code === 'rate_limited' && wait !== null) {
      return t('errors.rate_limited_wait', { time: clock(wait) })
    }
    if (err.code === 'cooldown_active' && wait !== null && wait > 0) {
      return t('errors.cooldown_wait', { minutes: Math.max(1, Math.ceil(wait / 60)) })
    }
    // Ошибки HTTP 429 без своего кода (например, от прокси) тоже объясняем словами.
    return t(key)
  }

  /** Код ошибки запуска (`run.error`) или ошибки запроса → текст. */
  function codeText(code: string | null | undefined): string {
    if (!code) return ''
    const known = RUN_FAILURE_KEYS[code] ?? ERROR_KEYS[code] ?? REQUEST_ERROR_KEYS[code]
    if (known) return t(known)
    const http = /^http_(\d{3})$/.exec(code)
    if (http) return t('requestErrors.http_status', { status: http[1] })
    return code
  }

  /**
   * Ошибки валидации полей: ключ — путь без префикса `body`, например `flow.0.path`.
   * Сообщения pydantic на английском, поэтому переводим по `type`.
   */
  function fieldErrors(err: unknown): Record<string, FieldError> {
    const result: Record<string, FieldError> = {}
    if (!(err instanceof ApiError)) return result
    for (const issue of err.validationIssues) {
      const loc = issue.loc[0] === 'body' ? issue.loc.slice(1) : issue.loc
      // Для объединений pydantic добавляет имя варианта (`ConstantProfileIn`, тег `step`,
      // `function-after[...]`) — такие сегменты пропускаем.
      const path = loc
        .filter((part, index) => {
          if (typeof part === 'number') return true
          if (/^[A-Z]|[[(]/.test(part)) return false
          return !(loc[index - 1] === 'load_profile' && ['constant', 'ramp_up', 'step'].includes(part))
        })
        .join('.')
      const stepField = /^flow\.(\d+)\.([a-z_]+)/.exec(path)
      if (stepField) {
        // Ошибки шагов сервер пишет по-английски: показываем готовую фразу по названию поля.
        const n = Number(stepField[1]) + 1
        const field = stepField[2] ?? ''
        const known = STEP_FIELD_KEYS[field]
        result[path] ??= { text: known ? t(known, { n }) : t('editor.fieldErrors.unknown', { n, field: field.replace(/_/g, ' ') }) }
        continue
      }
      const key = VALIDATION_TYPE_KEYS[issue.type]
      const entry: FieldError = key
        ? { text: t(key), detail: issue.type === 'value_error' ? issue.msg : undefined }
        : { text: t('validation.invalid'), detail: issue.msg }
      result[path] ??= entry
    }
    return result
  }

  return { errorText, codeText, fieldErrors }
}
