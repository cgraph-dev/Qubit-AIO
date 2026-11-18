/* Presentation-only 2Five skin for the vendored Habblaud chrome.
 *
 * The visual source is ChatGPT's Stage 4 SVG chrome, mapped onto the real
 * Habblaud selectors by Perplexity's Stage 3 merge. Every rule is scoped to
 * `html body .ui-root` so it survives the vendored async stylesheet order.
 * This file contains CSS only: no button, toggle or checkbox mutation, and no
 * React tree. Sakuga owns those controls.
 */
const STYLE_ID = "qubit-office-ui-skin";

const SKIN_CSS = String.raw`
@media (width >= 601px) {
  html body .ui-root {
    --top-h: 74px;
    --gap: 8px;
    --feed-head: 38px;
  }

  html body .ui-root.has-usage-row {
    --top-h: 134px;
  }
}

@media (width >= 901px) {
  html body .ui-root {
    --side-w: 314px;
    --drawer-w: 320px;
    --feed-max: 636px;
    --feed-h: 214px;
  }
}

html body .ui-root .ui-topbar {
  background-color: #4C0D27;
  background-image:
    url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='74' viewBox='0 0 24 74'%3E%3Cpath d='M2 6H18L22 10V64L18 68H2' fill='none' stroke='%23EFAF67' stroke-width='1.5' stroke-opacity='0.65'/%3E%3Crect x='5' y='34' width='6' height='6' transform='rotate(45 8 37)' fill='%23EB5086'/%3E%3C/svg%3E"),
    url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='74' viewBox='0 0 24 74'%3E%3Cpath d='M22 6H6L2 10V64L6 68H22' fill='none' stroke='%23EFAF67' stroke-width='1.5' stroke-opacity='0.65'/%3E%3Crect x='13' y='34' width='6' height='6' transform='rotate(45 16 37)' fill='%23EB5086'/%3E%3C/svg%3E"),
    linear-gradient(180deg, #5A1030 0%, #4C0D27 62%, #2C1637 100%);
  background-repeat: no-repeat, no-repeat, no-repeat;
  background-position: left 4px center, right 4px center, 0 0;
  background-size: 24px 100%, 24px 100%, 100% 100%;
  border-bottom: 2px solid #C18867;
  box-shadow:
    inset 0 1px 0 rgba(255, 224, 146, 0.24),
    inset 0 -1px 0 rgba(239, 175, 103, 0.45),
    0 6px 18px rgba(10, 4, 16, 0.72);
  padding-inline: 14px;
}

html body .ui-root .ui-counters {
  background: #14081E;
  border: 1px solid #C18867;
  border-radius: 6px;
  box-shadow: inset 0 0 0 1px rgba(118, 31, 119, 0.55);
  padding: 3px 4px;
  gap: 4px;
}

html body .ui-root div.ui-counter {
  background: linear-gradient(180deg, #2C1637 0%, #14081E 100%);
  border: 1px solid rgba(193, 136, 103, 0.45);
  border-radius: 4px;
  color: #A2758F;
  padding: 4px 8px;
}

html body .ui-root div.ui-counter .ui-counter__value {
  color: #FFE092;
  font-weight: 700;
}

html body .ui-root div.ui-counter .ui-counter__label {
  color: #EBD2C3;
}

html body .ui-root .ui-topbar__right .ui-btn-group {
  background: #14081E;
  border: 1px solid #C18867;
  border-radius: 6px;
  box-shadow: inset 0 0 0 1px rgba(118, 31, 119, 0.45);
  padding: 2px;
}

html body .ui-root .ui-brand {
  background: linear-gradient(180deg, #2C1637 0%, #14081E 100%);
  border: 1px solid #EFAF67;
  border-radius: 6px;
  box-shadow:
    inset 0 0 0 1px rgba(255, 224, 146, 0.22),
    0 2px 8px rgba(10, 4, 16, 0.55);
  padding: 6px 10px;
  gap: 8px;
}

html body .ui-root .ui-brand__name {
  color: #FFE092;
  text-shadow: 0 1px 0 #14081E;
}

html body .ui-root .ui-topbar__status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

html body .ui-root .ui-pill {
  background: #2C1637;
  border: 1px solid #C18867;
  border-radius: 999px;
  box-shadow: inset 0 0 0 1px rgba(118, 31, 119, 0.45);
  color: #EBD2C3;
  padding: 4px 10px;
}

html body .ui-root .ui-pill.is-open {
  background: linear-gradient(180deg, #391944 0%, #2C1637 100%);
  border-color: #EFAF67;
  color: #FFE092;
}

html body .ui-root .ui-pill.is-connecting,
html body .ui-root .ui-pill.is-mock {
  border-color: #EFAF67;
  color: #FFE092;
}

html body .ui-root .ui-pill.is-closed {
  border-color: #F54C86;
  color: #F54C86;
}

html body .ui-root .ui-pill__dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: radial-gradient(circle at 35% 35%, #FFE092 0%, #4FD18B 55%, #1E6F47 100%);
  box-shadow: 0 0 0 1px #14081E, 0 0 6px rgba(79, 209, 139, 0.65);
}

html body .ui-root .ui-pill.is-connecting .ui-pill__dot,
html body .ui-root .ui-pill.is-mock .ui-pill__dot {
  background: radial-gradient(circle at 35% 35%, #FFE092 0%, #EFAF67 65%, #C18867 100%);
  box-shadow: 0 0 0 1px #14081E, 0 0 6px rgba(239, 175, 103, 0.65);
}

html body .ui-root .ui-pill.is-closed .ui-pill__dot {
  background: radial-gradient(circle at 35% 35%, #FFE092 0%, #F54C86 60%, #761F77 100%);
  box-shadow: 0 0 0 1px #14081E, 0 0 6px rgba(245, 76, 134, 0.7);
}

html body .ui-root .ui-panel.ui-sidebar {
  background: linear-gradient(180deg, #1A0B26 0%, #14081E 100%);
  border: 8px solid transparent;
  border-radius: 6px;
  border-image-source: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='48' height='48' viewBox='0 0 48 48'%3E%3Crect x='1' y='1' width='46' height='46' rx='5' fill='%2314081E' stroke='%23C18867' stroke-width='2'/%3E%3Crect x='4' y='4' width='40' height='40' rx='3' fill='none' stroke='%23761F77' stroke-width='1'/%3E%3Cpath d='M2 14V5L5 2H14M34 2H43L46 5V14M46 34V43L43 46H34M14 46H5L2 43V34' fill='none' stroke='%23EFAF67' stroke-width='2'/%3E%3Cpath d='M5 12V6H12M36 6H42V12M42 36V42H36M12 42H6V36' fill='none' stroke='%23FFE092' stroke-width='1'/%3E%3Crect x='5' y='5' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='40' y='5' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='40' y='40' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='5' y='40' width='3' height='3' fill='%23EB5086'/%3E%3C/svg%3E");
  border-image-slice: 16 fill;
  border-image-width: 12px;
  border-image-repeat: stretch;
  box-shadow: 0 12px 28px rgba(8, 3, 14, 0.78);
  backdrop-filter: none;
}

@media (width >= 901px) {
  html body .ui-root .ui-panel.ui-sidebar {
    bottom: calc(var(--gap) * 2 + 38px);
  }
}

html body .ui-root .ui-side__head {
  background: linear-gradient(180deg, #5A1030 0%, #4C0D27 100%);
  border-bottom: 1px solid #C18867;
  box-shadow: inset 0 -1px 0 rgba(255, 224, 146, 0.22);
  padding: 10px 12px;
}

html body .ui-root .ui-side__title h2 {
  color: #FFE092;
  letter-spacing: 0.04em;
  text-shadow: 0 1px 0 #14081E;
}

html body .ui-root .ui-side__empty {
  color: #A2758F;
}

html body .ui-root .ui-search {
  background: #2C1637;
  border: 1px solid #C18867;
  border-radius: 4px;
  box-shadow: inset 0 1px 3px rgba(10, 4, 16, 0.65);
  margin: 8px 10px;
}

html body .ui-root .ui-search__icon {
  width: 16px;
  height: 16px;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 16 16'%3E%3Ccircle cx='7' cy='7' r='4.5' fill='%2314081E' stroke='%23EFAF67' stroke-width='1.5'/%3E%3Cpath d='M5.2 5.2A2.5 2.5 0 0 1 8.5 4.8' fill='none' stroke='%23FFE092' stroke-width='1' stroke-linecap='round'/%3E%3Cpath d='M10.5 10.5L14 14' stroke='%23EB5086' stroke-width='2' stroke-linecap='round'/%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: center;
  background-size: 14px 14px;
}

html body .ui-root .ui-search__icon > svg,
html body .ui-root .ui-search__icon .ui-px-icon {
  opacity: 0;
}

html body .ui-root .ui-search__input {
  background: transparent;
  color: #EBD2C3;
}

html body .ui-root .ui-search__input::placeholder {
  color: #A2758F;
  opacity: 1;
}

html body .ui-root .ui-kbd {
  background: #14081E;
  border: 1px solid rgba(193, 136, 103, 0.65);
  border-radius: 3px;
  color: #FFE092;
}

html body .ui-root .ui-rooms {
  gap: 8px;
  padding: 4px 8px 10px;
}

html body .ui-root .ui-room {
  background: rgba(20, 8, 30, 0.88);
  border: 1px solid rgba(193, 136, 103, 0.52);
  border-radius: 6px;
  box-shadow: inset 0 0 0 1px rgba(118, 31, 119, 0.32);
  overflow: hidden;
}

html body .ui-root .ui-room__head {
  position: relative;
  background: linear-gradient(90deg, #4C0D27 0%, #2C1637 100%);
  border-bottom: 1px solid rgba(193, 136, 103, 0.45);
  color: #EBD2C3;
  padding-right: 26px;
}

html body .ui-root .ui-room__head::before {
  background: var(--room-bar, #EB5086);
  width: 3px;
}

html body .ui-root .ui-room__head::after {
  content: "";
  position: absolute;
  right: 8px;
  top: 50%;
  width: 12px;
  height: 12px;
  transform: translateY(-50%);
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12'%3E%3Cpath d='M2.5 4.25L6 7.75L9.5 4.25' fill='none' stroke='%23FFE092' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: center;
  pointer-events: none;
}

html body .ui-root .ui-room__head[aria-expanded="false"]::after {
  transform: translateY(-50%) rotate(-90deg);
}

html body .ui-root .ui-room__head:hover,
html body .ui-root .ui-room__head.is-selected {
  background: linear-gradient(90deg, #761F77 0%, #4C0D27 100%);
  border-bottom-color: #EFAF67;
}

html body .ui-root .ui-room__name {
  color: #FFE092;
  font-weight: 600;
}

html body .ui-root .ui-room__count {
  background: #14081E;
  border: 1px solid #EFAF67;
  border-radius: 999px;
  color: #FFE092;
  padding: 1px 7px;
}

html body .ui-root .ui-room__path,
html body .ui-root .ui-room__tasks,
html body .ui-root .ui-room__tasks-text {
  color: #A2758F;
}

html body .ui-root .ui-nodes {
  padding: 4px;
  gap: 3px;
}

html body .ui-root .ui-agent {
  background: #14081E;
  border: 1px solid rgba(118, 31, 119, 0.35);
  border-radius: 4px;
  color: #EBD2C3;
}

html body .ui-root .ui-agent:hover {
  background: #2C1637;
  border-color: #C18867;
}

html body .ui-root .ui-agent.is-selected {
  background: linear-gradient(90deg, rgba(118, 31, 119, 0.52) 0%, #2C1637 100%);
  border-color: #EFAF67;
  box-shadow: inset 3px 0 0 #EB5086;
}

html body .ui-root .ui-agent.is-waiting {
  border-color: rgba(239, 175, 103, 0.72);
}

html body .ui-root .ui-avatar {
  background: #2C1637;
  border: 1px solid #C18867;
  border-radius: 4px;
  box-shadow: inset 0 0 0 1px rgba(255, 224, 146, 0.18);
}

html body .ui-root .ui-agent.is-selected .ui-avatar {
  border-color: #FFE092;
}

html body .ui-root .ui-agent__name {
  color: #EBD2C3;
  font-weight: 600;
}

html body .ui-root .ui-agent.is-selected .ui-agent__name {
  color: #FFE092;
}

html body .ui-root .ui-role {
  background: #2C1637;
  border: 1px solid rgba(193, 136, 103, 0.5);
  color: #EFAF67;
}

html body .ui-root .ui-agent__task {
  color: #EBD2C3;
}

html body .ui-root .ui-agent__since,
html body .ui-root .ui-activity,
html body .ui-root .ui-activity__text,
html body .ui-root .ui-activity__time,
html body .ui-root .ui-subs__caption {
  color: #A2758F;
}

html body .ui-root .ui-agent:hover .ui-activity__text,
html body .ui-root .ui-agent.is-selected .ui-activity__text,
html body .ui-root .ui-agent.is-selected .ui-agent__since {
  color: #EBD2C3;
}

html body .ui-root .ui-activity__count {
  background: #761F77;
  border: 1px solid #EB5086;
  color: #FFE092;
}

html body .ui-root .ui-status-dot {
  border-radius: 999px;
  box-shadow: 0 0 0 1.5px #14081E;
}

html body .ui-root .ui-status-dot.is-working {
  background: radial-gradient(circle at 35% 35%, #FFE092 0%, #4FD18B 65%, #1B7A4E 100%);
}

html body .ui-root .ui-status-dot.is-waiting {
  background: radial-gradient(circle at 35% 35%, #FFFFFF 0%, #FFE092 60%, #EFAF67 100%);
}

html body .ui-root .ui-status-dot.is-done {
  background: radial-gradient(circle at 35% 35%, #FFE092 0%, #EFAF67 70%, #C18867 100%);
}

html body .ui-root .ui-status-dot.is-shell {
  background: radial-gradient(circle at 35% 35%, #FFE092 0%, #F54C86 65%, #761F77 100%);
}

html body .ui-root .ui-status-dot.is-idle {
  background: #A2758F;
}

html body .ui-root .ui-status-dot.is-offline {
  background: #C18867;
  opacity: 0.65;
}

html body .ui-root .ui-panel.ui-feed {
  background: linear-gradient(180deg, #1A0B26 0%, #14081E 100%);
  border: 8px solid transparent;
  border-radius: 6px;
  border-image-source: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='48' height='48' viewBox='0 0 48 48'%3E%3Crect x='1' y='1' width='46' height='46' rx='5' fill='%2314081E' stroke='%23C18867' stroke-width='2'/%3E%3Crect x='4' y='4' width='40' height='40' rx='3' fill='none' stroke='%23761F77' stroke-width='1'/%3E%3Cpath d='M2 14V5L5 2H14M34 2H43L46 5V14M46 34V43L43 46H34M14 46H5L2 43V34' fill='none' stroke='%23EFAF67' stroke-width='2'/%3E%3Cpath d='M5 12V6H12M36 6H42V12M42 36V42H36M12 42H6V36' fill='none' stroke='%23FFE092' stroke-width='1'/%3E%3Crect x='5' y='5' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='40' y='5' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='40' y='40' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='5' y='40' width='3' height='3' fill='%23EB5086'/%3E%3C/svg%3E");
  border-image-slice: 16 fill;
  border-image-width: 12px;
  border-image-repeat: stretch;
  box-shadow: 0 12px 28px rgba(8, 3, 14, 0.78);
  backdrop-filter: none;
}

html body .ui-root .ui-feed__head {
  height: var(--feed-head, 38px);
  background: linear-gradient(180deg, #5A1030 0%, #4C0D27 100%);
  border-bottom: 1px solid #C18867;
  box-shadow: inset 0 -1px 0 rgba(255, 224, 146, 0.22);
  padding-inline: 10px;
}

html body .ui-root .ui-feed__title h2 {
  color: #FFE092;
  letter-spacing: 0.04em;
  text-shadow: 0 1px 0 #14081E;
}

html body .ui-root .ui-feed__filter {
  background: #2C1637;
  border: 1px solid #C18867;
  border-radius: 999px;
  color: #FFE092;
  padding: 1px 8px;
}

html body .ui-root .ui-feed__ticker,
html body .ui-root .ui-feed__empty {
  color: #A2758F;
}

html body .ui-root .ui-feed__item + .ui-feed__item {
  border-top: 1px solid rgba(118, 31, 119, 0.35);
}

html body .ui-root .ui-feed__row {
  background: transparent;
  border-radius: 4px;
  color: #EBD2C3;
}

html body .ui-root .ui-feed__row:hover {
  background: #2C1637;
}

html body .ui-root .ui-feed__time,
html body .ui-root .ui-feed__room {
  color: #A2758F;
}

html body .ui-root .ui-feed__row:hover .ui-feed__time,
html body .ui-root .ui-feed__row:hover .ui-feed__room {
  color: #EBD2C3;
}

html body .ui-root .ui-feed__who {
  color: #FFE092;
  font-weight: 600;
}

html body .ui-root .ui-feed__icon {
  color: #EB5086;
}

html body .ui-root .ui-feed__text {
  color: #EBD2C3;
}

/* Iframe rules in office-ui-skin.ts */
html body .ui-root .ui-panel.ui-drawer,
html body .ui-root .ui-popover {
  background: linear-gradient(180deg, #1A0B26 0%, #14081E 100%);
  border: 8px solid transparent;
  border-radius: 6px;
  border-image-source: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='48' height='48' viewBox='0 0 48 48'%3E%3Crect x='1' y='1' width='46' height='46' rx='5' fill='%2314081E' stroke='%23C18867' stroke-width='2'/%3E%3Crect x='4' y='4' width='40' height='40' rx='3' fill='none' stroke='%23761F77' stroke-width='1'/%3E%3Cpath d='M2 14V5L5 2H14M34 2H43L46 5V14M46 34V43L43 46H34M14 46H5L2 43V34' fill='none' stroke='%23EFAF67' stroke-width='2'/%3E%3Cpath d='M5 12V6H12M36 6H42V12M42 36V42H36M12 42H6V36' fill='none' stroke='%23FFE092' stroke-width='1'/%3E%3Crect x='5' y='5' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='40' y='5' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='40' y='40' width='3' height='3' fill='%23EB5086'/%3E%3Crect x='5' y='40' width='3' height='3' fill='%23EB5086'/%3E%3C/svg%3E");
  border-image-slice: 16 fill;
  border-image-width: 12px;
  border-image-repeat: stretch;
  box-shadow: 0 14px 32px rgba(8, 3, 14, 0.82);
  backdrop-filter: none;
}

html body .ui-root .ui-dialog {
  background: #14081E;
  color: #EBD2C3;
  border: 10px solid transparent;
  border-radius: 8px;
  border-image-source: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='60' height='60' viewBox='0 0 60 60'%3E%3Crect x='1' y='1' width='58' height='58' rx='6' fill='%2314081E' stroke='%23C18867' stroke-width='2'/%3E%3Crect x='4' y='4' width='52' height='52' rx='4' fill='none' stroke='%23EFAF67' stroke-width='1.5'/%3E%3Crect x='7' y='7' width='46' height='46' rx='2' fill='none' stroke='%23761F77' stroke-width='1'/%3E%3Cpath d='M2 18V6L6 2H18M42 2H54L58 6V18M58 42V54L54 58H42M18 58H6L2 54V42' fill='none' stroke='%23FFE092' stroke-width='1.5'/%3E%3Crect x='28' y='2' width='4' height='4' transform='rotate(45 30 4)' fill='%23EB5086'/%3E%3Crect x='28' y='54' width='4' height='4' transform='rotate(45 30 56)' fill='%23EB5086'/%3E%3Crect x='6' y='6' width='4' height='4' fill='%23F54C86'/%3E%3Crect x='50' y='6' width='4' height='4' fill='%23F54C86'/%3E%3Crect x='50' y='50' width='4' height='4' fill='%23F54C86'/%3E%3Crect x='6' y='50' width='4' height='4' fill='%23F54C86'/%3E%3C/svg%3E");
  border-image-slice: 20 fill;
  border-image-width: 14px;
  border-image-repeat: stretch;
  box-shadow: 0 20px 48px rgba(6, 2, 12, 0.88);
}

html body .ui-root .ui-dialog::backdrop,
html body .ui-root .ui-scrim {
  background: rgba(10, 4, 16, 0.72);
}

html body .ui-root .ui-drawer__bar,
html body .ui-root .ui-dialog__head {
  background: linear-gradient(180deg, #5A1030 0%, #4C0D27 100%);
  border-bottom: 1px solid #C18867;
  box-shadow: inset 0 -1px 0 rgba(255, 224, 146, 0.22);
}

html body .ui-root .ui-drawer__kind,
html body .ui-root .ui-dialog__head h2 {
  color: #FFE092;
  letter-spacing: 0.04em;
}

html body .ui-root .ui-hero,
html body .ui-root .ui-room-hero {
  background: #2C1637;
  border-bottom: 1px solid rgba(193, 136, 103, 0.45);
}

html body .ui-root .ui-tip {
  background: linear-gradient(180deg, #2C1637 0%, #14081E 100%);
  border: 1px solid #EFAF67;
  border-radius: 6px;
  box-shadow:
    inset 0 0 0 1px rgba(235, 80, 134, 0.35),
    0 8px 20px rgba(8, 3, 14, 0.82);
  color: #EBD2C3;
}

html body .ui-root .ui-tip__name {
  color: #FFE092;
}

html body .ui-root .ui-tip__since,
html body .ui-root .ui-tip__mood {
  color: #A2758F;
}

html body .ui-root .ui-set-group {
  background: rgba(44, 22, 55, 0.62);
  border: 1px solid rgba(193, 136, 103, 0.52);
  border-radius: 6px;
  box-shadow: inset 0 0 0 1px rgba(118, 31, 119, 0.35);
  padding: 10px 12px;
}

html body .ui-root .ui-set-group + .ui-set-group {
  margin-top: 10px;
}

html body .ui-root .ui-set-group h3 {
  color: #FFE092;
  border-bottom: 1px solid rgba(193, 136, 103, 0.35);
  padding-bottom: 6px;
  margin-bottom: 8px;
  letter-spacing: 0.04em;
}

html body .ui-root .ui-set + .ui-set {
  border-top: 1px solid rgba(118, 31, 119, 0.32);
}

html body .ui-root .ui-set__label {
  color: #EBD2C3;
  font-weight: 500;
}

html body .ui-root .ui-set__hint {
  color: #EBD2C3;
  opacity: 0.84;
}

html body .ui-root .ui-seg {
  background: #14081E;
  border: 1px solid #C18867;
  border-radius: 5px;
  box-shadow: inset 0 1px 2px rgba(10, 4, 16, 0.65);
  padding: 2px;
}

html body .ui-root .ui-snd__details > summary {
  color: #FFE092;
}

/* Iframe scrollbars in office-ui-skin.ts */
html body .ui-root .ui-side__scroll,
html body .ui-root .ui-feed__scroll,
html body .ui-root .ui-drawer__body,
html body .ui-root .ui-dialog__body {
  scrollbar-width: thin;
  scrollbar-color: #C18867 #14081E;
}

html body .ui-root .ui-side__scroll::-webkit-scrollbar,
html body .ui-root .ui-feed__scroll::-webkit-scrollbar,
html body .ui-root .ui-drawer__body::-webkit-scrollbar,
html body .ui-root .ui-dialog__body::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

html body .ui-root .ui-side__scroll::-webkit-scrollbar-track,
html body .ui-root .ui-feed__scroll::-webkit-scrollbar-track,
html body .ui-root .ui-drawer__body::-webkit-scrollbar-track,
html body .ui-root .ui-dialog__body::-webkit-scrollbar-track {
  background: #14081E;
  border-left: 1px solid rgba(118, 31, 119, 0.45);
}

html body .ui-root .ui-side__scroll::-webkit-scrollbar-thumb,
html body .ui-root .ui-feed__scroll::-webkit-scrollbar-thumb,
html body .ui-root .ui-drawer__body::-webkit-scrollbar-thumb,
html body .ui-root .ui-dialog__body::-webkit-scrollbar-thumb {
  background: linear-gradient(180deg, #EFAF67 0%, #C18867 100%);
  border: 1px solid #14081E;
  border-radius: 4px;
}

html body .ui-root .ui-side__scroll::-webkit-scrollbar-thumb:hover,
html body .ui-root .ui-feed__scroll::-webkit-scrollbar-thumb:hover,
html body .ui-root .ui-drawer__body::-webkit-scrollbar-thumb:hover,
html body .ui-root .ui-dialog__body::-webkit-scrollbar-thumb:hover {
  background: #FFE092;
}

/* Iframe non-control focus rings in office-ui-skin.ts */
html body .ui-root .ui-search:focus-within {
  border-color: #FFE092;
  box-shadow:
    0 0 0 2px rgba(235, 80, 134, 0.55),
    inset 0 1px 3px rgba(10, 4, 16, 0.65);
}

html body .ui-root .ui-search__input:focus-visible {
  outline: none;
}

html body .ui-root a:focus-visible,
html body .ui-root summary:focus-visible,
html body .ui-root select:focus-visible,
html body .ui-root textarea:focus-visible {
  outline: 2px solid #FFE092;
  outline-offset: 2px;
  box-shadow: 0 0 0 4px rgba(235, 80, 134, 0.45);
}
`;

/** The scoped CSS rules. Kept as an array for the focused unit tests. */
export function officeUiSkinRules(): string[] {
  return [SKIN_CSS];
}

/** Install the skin in a same-origin office iframe; returns an undo function. */
export function installOfficeUiSkin(win: Window): () => void {
  const doc = win.document;
  const existing = doc.getElementById(STYLE_ID);
  if (existing) existing.remove();
  const style = doc.createElement("style");
  style.id = STYLE_ID;
  style.setAttribute("data-office-ui-skin", "");
  style.textContent = SKIN_CSS;
  doc.head.appendChild(style);

  // Habblaud appends its stylesheets asynchronously. If a late <link> lands
  // after this style, move the style to the end; the scoped selectors already
  // win on specificity, this just keeps the cascade deterministic.
  const ensureLast = () => {
    if (!style.isConnected) return;
    if (doc.head.lastElementChild !== style) doc.head.appendChild(style);
  };
  const obs = new win.MutationObserver(ensureLast);
  obs.observe(doc.head, { childList: true });

  return () => {
    obs.disconnect();
    style.remove();
  };
}
