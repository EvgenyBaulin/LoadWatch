// Нагрузка словами: числа со склонением («1 запрос», «2 запроса», «5 запросов»).

import { useI18n } from 'vue-i18n'
import { useFormat } from '@/composables/useFormat'
import { tk } from '@/i18n'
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
      steps: stepCount(s.stepRates.length),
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
          steps: stepCount(s.stepRates.length),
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

  return { requests, ofRequests, perSecond, seconds, stepCount, cardLine, sentences }
}
