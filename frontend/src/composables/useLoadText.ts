// Нагрузка словами: числа со склонением («1 запрос», «2 запроса», «5 запросов»).

import { useI18n } from 'vue-i18n'
import { useFormat } from '@/composables/useFormat'
import { tk } from '@/i18n'
import { LIMIT_PART_KEYS } from '@/i18n/labels'
import type { LoadFieldKind, LoadFieldRow } from '@/utils/loadClamp'
import type { LoadSummary } from '@/utils/loadSummary'

export type SummaryMode = 'card' | 'sentence'

export function useLoadText() {
  const { t } = useI18n()
  const fmt = useFormat()

  // Форма склонения выбирается по округлённому значению; дробные числа склоняются как «2».
  function plural(key: string, value: number): string {
    const rounded = Math.round(value * 10) / 10
    return t(key, { n: fmt.num(rounded, 1) }, Number.isInteger(rounded) ? rounded : 2)
  }

  const requests = (n: number): string => plural(tk('units.requests'), Math.round(n))
  const perSecond = (n: number): string => plural(tk('units.requestsPerSecond'), n)
  /** «из 1 050 запросов»: форма после предлога «из». */
  const ofRequests = (n: number): string => plural(tk('units.ofRequests'), Math.round(n))
  const seconds = (n: number): string => plural(tk('units.seconds'), n)
  const stepCount = (n: number): string => plural(tk('units.steps'), n)
  /** «До 4 ступеней»: форма после предлога «до». */
  const upToSteps = (n: number): string => plural(tk('units.upToSteps'), n)

  /** Частоты ступеней списком; длинный ряд сокращается до начала и конца. */
  function rateList(rates: number[]): string {
    const list = rates.map((rate) => fmt.num(Math.round(rate * 10) / 10, 1))
    if (list.length <= 8) return list.join(', ')
    return `${list.slice(0, 5).join(', ')}, …, ${list[list.length - 1]}`
  }

  /** Короткая строка для карточки готового сценария. */
  function cardLine(s: LoadSummary): string {
    if (s.type === 'constant') {
      return t('templates.load.constant', {
        rate: perSecond(s.peakRps),
        duration: seconds(s.durationSec),
        total: requests(s.totalRequests),
      })
    }
    if (s.type === 'ramp_up') {
      return t('templates.load.ramp_up', {
        from: fmt.num(Math.round(s.startRps * 10) / 10, 1),
        to: perSecond(s.peakRps),
        duration: seconds(s.rampSec + s.holdSec),
        total: requests(s.totalRequests),
      })
    }
    return t('templates.load.step', {
      steps: upToSteps(s.stepRates.length),
      duration: seconds(s.stepDurationSec),
      from: fmt.num(Math.round((s.stepRates[0] ?? 0) * 10) / 10, 1),
      to: perSecond(s.peakRps),
    })
  }

  /** Предложения под профилем в редакторе; пересчитываются при правке формы. */
  function sentences(s: LoadSummary): string[] {
    const out: string[] = []
    if (s.type === 'constant') {
      out.push(
        t('editor.summary.constant', {
          total: requests(s.totalRequests),
          duration: seconds(s.durationSec),
          rate: perSecond(s.peakRps),
        }),
      )
    } else if (s.type === 'ramp_up') {
      out.push(
        t('editor.summary.ramp_up', {
          from: fmt.num(Math.round(s.startRps * 10) / 10, 1),
          to: perSecond(s.peakRps),
          ramp: seconds(s.rampSec),
        }),
      )
      if (s.holdSec > 0) out.push(t('editor.summary.hold', { hold: seconds(s.holdSec) }))
      out.push(t('editor.summary.total', { total: requests(s.totalRequests) }))
    } else {
      out.push(
        t('editor.summary.step', {
          steps: upToSteps(s.stepRates.length),
          duration: seconds(s.stepDurationSec),
          rates: rateList(s.stepRates),
          unit: plural(tk('units.perSecond'), s.peakRps),
        }),
      )
      out.push(t('editor.summary.stepStop', { pct: fmt.num(s.maxErrorPct, 1) }))
    }
    if (s.perPass > 1) out.push(t('editor.summary.perPass', { requests: requests(s.perPass) }))
    return out
  }

  const passesPerSecond = (n: number): string => plural(tk('units.passesPerSecond'), n)

  /**
   * Значение поля профиля словами. Частота — в запросах в секунду, если в потоке один шаг,
   * иначе в проходах сценария в секунду (один проход — несколько запросов).
   */
  function fieldValue(kind: LoadFieldKind, value: number, passLength: number): string {
    if (kind === 'seconds') return seconds(value)
    if (kind === 'rate') return passLength > 1 ? passesPerSecond(value) : perSecond(value)
    if (kind === 'percent') return t('units.percent', { n: fmt.num(Math.round(value * 10) / 10, 1) })
    if (kind === 'ms') return t('units.ms', { n: fmt.num(value, 1) })
    return fmt.num(Math.round(value * 10) / 10, 1)
  }

  /** Прежнее значение без единицы («вместо 400»): единица уже названа у нового значения. */
  function fieldWas(kind: LoadFieldKind, value: number): string {
    if (kind === 'percent' || kind === 'ms') return fieldValue(kind, value, 1)
    return fmt.num(Math.round(value * 10) / 10, 1)
  }

  /**
   * Одно предложение про всё, что сервер урезал: «6 ступеней вместо 10 (до 60 запросов в секунду
   * вместо 100)». Частоты пересчитываются в запросы в секунду по числу шагов потока.
   * Пустая строка, если ничего не урезано.
   */
  function clampNotice(rows: LoadFieldRow[], requested: LoadSummary | null, effective: LoadSummary | null, passLength: number): string {
    const parts: string[] = []
    for (const row of rows) {
      if (!row.clamped) continue
      const key = LIMIT_PART_KEYS[row.key]
      if (row.kind === 'rate') {
        parts.push(
          t(key, {
            now: perSecond(row.effective * passLength),
            was: fmt.num(Math.round(row.requested * passLength * 10) / 10, 1),
          }),
        )
      } else if (row.kind === 'seconds') {
        parts.push(t(key, { now: seconds(row.effective), was: fmt.num(row.requested, 1) }))
      } else if (row.key === 'max_steps') {
        let part = t(key, { now: stepCount(row.effective), was: fmt.num(row.requested, 0) })
        if (requested && effective && requested.peakRps !== effective.peakRps) {
          part += ' ' + t('editor.limit.peak', { now: perSecond(effective.peakRps), was: fmt.num(Math.round(requested.peakRps * 10) / 10, 1) })
        }
        parts.push(part)
      } else {
        parts.push(t(key, { now: fieldValue(row.kind, row.effective, passLength), was: fieldWas(row.kind, row.requested) }))
      }
    }
    return parts.length ? t('editor.limit.title', { parts: parts.join('; ') }) : ''
  }

  return { passesPerSecond, fieldValue, fieldWas, clampNotice, requests, ofRequests, perSecond, seconds, stepCount, cardLine, sentences }
}
