<template>
  <div v-if="loading && !data" class="empty">正在加载节日日历…</div>
  <div v-else-if="errorMsg" class="empty err">{{ errorMsg }}</div>
  <template v-else-if="data">
    <section class="panel head-panel">
      <div>
        <b>节日日历</b>
        <div class="sub">
          公历节日 + 农历节日 + 二十四节气（1900-2100）。节日/节气当天 Bot 主题出图会把主题与习俗交给 LLM 自由发挥角色节日穿搭与场景（内置描述仅作灵感参考与本地兜底）；
          开启「节日画面写文字」后还会按概率挑一句短文字写进画面。
        </div>
      </div>
      <div class="nav">
        <n-button size="small" @click="shift(-1)">← 上个月</n-button>
        <b class="ym">{{ data.year }} 年 {{ data.month }} 月</b>
        <n-button size="small" @click="shift(1)">下个月 →</n-button>
        <n-button size="small" quaternary @click="goToday">回到本月</n-button>
      </div>
    </section>

    <section class="panel">
      <div class="weekdays">
        <div v-for="w in weekdays" :key="w" class="wd">{{ w }}</div>
      </div>
      <div class="grid">
        <div v-for="n in data.first_weekday" :key="'pad' + n" class="cell pad"></div>
        <div
          v-for="d in data.days"
          :key="d.date"
          class="cell"
          :class="{
            today: d.is_today,
            selected: selected && selected.date === d.date,
            event: !!d.festivals.length || !!d.jieqi,
            weekend: d.weekday === 5 || d.weekday === 6,
          }"
          @click="selected = d"
        >
          <div class="dnum">{{ d.day }}</div>
          <div class="lunar" v-if="d.lunar_text || d.jieqi">{{ d.lunar_text || d.jieqi }}</div>
          <div class="tags">
            <span v-for="f in d.festivals" :key="f.name" class="tag fest">{{ f.name }}</span>
            <span v-if="d.jieqi" class="tag jq">{{ d.jieqi }}</span>
          </div>
          <span v-if="d.egg" class="dot" title="当日出图彩蛋"></span>
        </div>
      </div>
    </section>

    <div class="grid2">
      <section class="panel" v-if="selected">
        <div class="head">
          <b>{{ selected.date }}</b>
          <span class="chip" v-if="selected.is_today">今天</span>
          <span class="chip" v-if="selected.egg">🎨 出图彩蛋：{{ selected.egg.name }}</span>
        </div>
        <ul class="kv">
          <li><span>农历</span><b>{{ selected.lunar_text || "—" }}{{ selected.ganzhi_text ? " · " + selected.ganzhi_text : "" }}</b></li>
          <li><span>节气</span><b>{{ selected.jieqi || "—" }}</b></li>
          <li v-if="selected.festivals.length">
            <span>节日</span>
            <b>
              <span v-for="f in selected.festivals" :key="f.name" class="fest-line">
                {{ f.name }}（{{ f.kind_label }}）{{ f.custom ? " · " + f.custom : "" }}
              </span>
            </b>
          </li>
        </ul>
        <template v-if="selected.egg">
          <div class="sub" v-if="selected.egg.custom">习俗：{{ selected.egg.custom }}</div>
          <div class="scene">{{ selected.egg.scene_zh }}</div>
          <div class="sub" v-if="selected.egg.phrases.length">
            可写进画面的短文字池（按用户与日期随机轮换，非全用）：
            <div class="chips">
              <span class="ph" v-for="p in selected.egg.phrases" :key="p">{{ p }}</span>
            </div>
          </div>
        </template>
        <div class="sub" v-else>当天没有节日或节气彩蛋，出图按日常场景走。</div>
      </section>
      <section class="panel" v-else>
        <div class="head"><b>某一天</b></div>
        <div class="sub">点击日历里的任意日期查看当天农历、节日习俗与出图彩蛋。</div>
      </section>

      <section class="panel">
        <div class="head">
          <b>本月节日与节气</b>
          <span class="sub">{{ data.events.length }} 项</span>
        </div>
        <div class="events" v-if="data.events.length">
          <div
            v-for="ev in data.events"
            :key="ev.date"
            class="ev"
            :class="{ active: selected && selected.date === ev.date }"
            @click="selectDate(ev.date)"
          >
            <span class="ev-day">{{ ev.date.slice(5) }}</span>
            <span class="ev-name">
              <span v-for="f in ev.festivals" :key="f.name" class="tag fest">{{ f.name }}</span>
              <span v-if="ev.jieqi" class="tag jq">{{ ev.jieqi }}</span>
            </span>
            <span class="ev-note">{{ ev.egg?.custom || ev.egg?.name || "" }}</span>
          </div>
        </div>
        <div v-else class="sub">本月没有节日或节气。</div>
      </section>
    </div>
  </template>
</template>

<script setup lang="ts">
import { NButton } from "naive-ui";
import { onMounted, ref } from "vue";
import { apiGet, type CalendarDay, type CalendarPayload } from "../api";

const weekdays = ["一", "二", "三", "四", "五", "六", "日"];

const data = ref<CalendarPayload | null>(null);
const selected = ref<CalendarDay | null>(null);
const loading = ref(false);
const errorMsg = ref("");

async function load(year?: number, month?: number) {
  loading.value = true;
  errorMsg.value = "";
  try {
    const params: Record<string, any> = {};
    if (year != null && month != null) {
      params.year = year;
      params.month = month;
    }
    const payload = await apiGet<CalendarPayload>("calendar", params);
    data.value = payload;
    const keep = selected.value
      ? payload.days.find((d) => d.date === selected.value?.date)
      : null;
    selected.value = keep || payload.days.find((d) => d.is_today) || null;
  } catch (e: any) {
    errorMsg.value = "加载节日日历失败：" + (e?.message || e);
  } finally {
    loading.value = false;
  }
}

function shift(delta: number) {
  if (!data.value) return;
  let y = data.value.year;
  let m = data.value.month + delta;
  if (m < 1) {
    m = 12;
    y -= 1;
  } else if (m > 12) {
    m = 1;
    y += 1;
  }
  if (y < 1900 || y > 2100) return;
  load(y, m);
}

function goToday() {
  selected.value = null;
  load();
}

function selectDate(date: string) {
  const hit = data.value?.days.find((d) => d.date === date);
  if (hit) selected.value = hit;
}

onMounted(() => load());
</script>

<style scoped>
.panel {
  background: var(--msw-panel);
  border: 1px solid var(--msw-line);
  border-radius: 14px;
  padding: 14px 16px;
  margin-bottom: 14px;
}
.head-panel {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.nav {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.ym {
  font-size: 14px;
  min-width: 96px;
  text-align: center;
}
.head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  flex-wrap: wrap;
}
.sub {
  color: var(--msw-sub);
  font-size: 12px;
  line-height: 1.6;
}
.weekdays,
.grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 6px;
}
.weekdays {
  margin-bottom: 6px;
}
.wd {
  text-align: center;
  font-size: 12px;
  color: var(--msw-sub);
  padding: 2px 0;
}
.cell {
  position: relative;
  min-height: 86px;
  border: 1px solid var(--msw-line);
  border-radius: 10px;
  padding: 6px 7px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
  overflow: hidden;
}
.cell.pad {
  cursor: default;
  border-color: transparent;
  background: transparent;
}
.cell:hover:not(.pad) {
  border-color: var(--msw-accent);
}
.cell.weekend .dnum {
  color: #c05656;
}
.cell.event {
  background: rgba(232, 106, 138, 0.05);
}
.cell.today {
  border-color: var(--msw-accent);
  box-shadow: 0 0 0 1px var(--msw-accent) inset;
}
.cell.selected {
  border-color: var(--msw-accent);
  background: rgba(232, 106, 138, 0.13);
}
.dnum {
  font-size: 14px;
  font-weight: 600;
}
.lunar {
  font-size: 10.5px;
  color: var(--msw-sub);
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  margin-top: 3px;
}
.tag {
  font-size: 10px;
  line-height: 1.5;
  padding: 0 5px;
  border-radius: 6px;
  white-space: nowrap;
}
.tag.fest {
  color: #fff;
  background: #e86a8a;
}
.tag.jq {
  color: #2f7d5b;
  background: rgba(47, 125, 91, 0.14);
}
html.msw-dark .tag.jq,
html[data-theme="dark"] .tag.jq {
  color: #8fe0b8;
  background: rgba(143, 224, 184, 0.16);
}
.dot {
  position: absolute;
  right: 7px;
  top: 8px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--msw-accent);
}
.grid2 {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 14px;
}
.kv {
  list-style: none;
  padding: 0;
  margin: 0 0 10px;
}
.kv li {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--msw-line);
  font-size: 13px;
}
.kv li span {
  color: var(--msw-sub);
  flex: 0 0 auto;
}
.kv li b {
  font-weight: 500;
  text-align: right;
}
.fest-line {
  display: block;
}
.chip {
  font-size: 11px;
  padding: 1px 8px;
  border-radius: 8px;
  background: rgba(232, 106, 138, 0.12);
  color: var(--msw-accent);
}
.scene {
  font-size: 12.5px;
  line-height: 1.7;
  background: rgba(232, 106, 138, 0.07);
  border-radius: 10px;
  padding: 8px 10px;
  margin: 8px 0;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 5px;
}
.ph {
  font-size: 11.5px;
  padding: 2px 8px;
  border-radius: 8px;
  border: 1px dashed var(--msw-line);
}
.events {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 360px;
  overflow: auto;
}
.ev {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid var(--msw-line);
  border-radius: 9px;
  cursor: pointer;
  font-size: 12.5px;
}
.ev:hover,
.ev.active {
  border-color: var(--msw-accent);
  background: rgba(232, 106, 138, 0.07);
}
.ev-day {
  font-weight: 600;
  min-width: 40px;
}
.ev-name {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}
.ev-note {
  color: var(--msw-sub);
  font-size: 11.5px;
  margin-left: auto;
  text-align: right;
}
.empty {
  color: var(--msw-sub);
  text-align: center;
  padding: 24px 0;
}
.empty.err {
  color: #c05656;
}
@media (max-width: 640px) {
  .cell {
    min-height: 70px;
    padding: 4px 4px;
  }
  .tag {
    font-size: 9px;
    padding: 0 3px;
  }
  .lunar {
    display: none;
  }
}
</style>
