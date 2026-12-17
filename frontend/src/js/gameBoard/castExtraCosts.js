// PAR-339 batch 3: the additional costs of a cast that `legal_actions` offers as a choice for the caster (RULE 601.2b,
// 601.2f): "exile any number of cards from your hand", "remove any number of counters", "choose a creature type". They
// reuse the generic cost-picker flow of castController.js (one optional pick per slot, finish at any time); this module
// only knows which action key opens which picker and how the type step looks. Plain functions, no board context.

import { escapeAttr, escapeHtml } from './html.js';
import { t } from '../i18n.js';

// The picker state for the next unanswered extra cost of `action`, or null when every one is answered (an empty
// "any number" pool answers itself with an empty list, written into `payload`). The caller merges it into
// `castTargeting` and renders; the answers travel under the keys the session reads for a cast.
export function extraCostPicker(action, payload) {
  const slots = (label, options, maximum) => Array.from({ length: maximum }, () => ({ label, options, optional: true }));
  const hand = action?.hand_exile_cost;
  if (hand && payload.hand_card_choices == null) {
    if (!hand.count_max) payload.hand_card_choices = [];
    else return { requirements: slots(t('bd.cast.handExileCard'), hand.options, hand.count_max), isHandExileChoice: true, finishOnSkip: true };
  }
  const counters = action?.counter_removal_cost;
  if (counters && payload.counter_choices == null) {
    if (!counters.count_max) payload.counter_choices = [];
    else {
      return {
        requirements: slots(t('bd.cast.counterRemovalHolder', { kind: counters.counter_kind }), counters.options, counters.count_max),
        isCounterRemovalChoice: true, finishOnSkip: true, repeatByCounters: true,
      };
    }
  }
  const type = action?.chosen_type_cost;
  if (type && !payload.chosen_type) {
    return { requirements: [{ label: t('bd.cast.chosenType'), options: [], optional: false }], isChosenTypeChoice: true, typeOptions: type.options };
  }
  return null;
}

// The picks of one cost, keyed by the answer key of the cast payload.
export function extraCostAnswer(ct) {
  const ids = ct.targets.map((target) => target.instance_id);
  if (ct.isHandExileChoice) return { hand_card_choices: ids };
  if (ct.isCounterRemovalChoice) return { counter_choices: ids };
  return null;
}

// RULE 601.2b: a holder is offered once per counter it carries, so "remaining" shrinks with every pick.
export function remainingCounters(ct, option) {
  const used = ct.targets.filter((target) => target.instance_id === option.instance_id).length;
  return (option.counters || 0) - used;
}

// The type step: a text field with the legal creature types as suggestions; the server re-validates the answer.
export function chosenTypeModalHtml(ct) {
  const suggestions = (ct.typeOptions || []).map((type) => `<option value="${escapeAttr(type)}"></option>`).join('');
  return `<div class="gf-modal-overlay"><div class="gf-modal gf-target-modal" role="dialog" aria-modal="true">
    <div class="gf-modal-head"><span class="gf-modal-icon">🐾</span><div>
      <h4>${escapeHtml(t('bd.cast.payCosts'))}: ${escapeHtml(t('bd.cast.chosenType'))}</h4></div></div>
    <form class="gf-choice-text" data-cast-chosen-type-form="${escapeAttr(ct.instanceId)}" novalidate>
      <label>${escapeHtml(t('bd.cast.chosenTypeInput'))}
        <input type="text" list="gf-cast-type-options" autocomplete="off" data-cast-chosen-type-input>
      </label>
      <datalist id="gf-cast-type-options">${suggestions}</datalist>
      <p data-cast-chosen-type-error role="alert"></p>
      <div class="gf-modal-foot">
        <button type="submit" class="primary">${escapeHtml(t('bd.common.confirm'))}</button>
        <button type="button" class="gf-decline" data-cast-target-cancel="${escapeAttr(ct.instanceId)}">✕ ${escapeHtml(t('common.cancel'))}</button>
      </div>
    </form></div></div>`;
}

// The announced type as the legal vocabulary spells it (lower case), or null when it is not one of the offered types.
export function matchChosenType(text, options) {
  const wanted = String(text || '').trim().toLowerCase();
  return (options || []).find((type) => type.toLowerCase() === wanted) || null;
}
