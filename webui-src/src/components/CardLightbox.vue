<template>
  <teleport to="body">
    <div v-if="show" class="msw-lightbox" @click.self="close">
      <div class="box" @click.stop>
        <div class="bar">
          <b>{{ title || "签卡大图" }}</b>
          <button type="button" class="close" aria-label="关闭" @click="close">✕</button>
        </div>
        <div class="stage">
          <div v-if="loading" class="hint">正在加载图卡…</div>
          <div v-else-if="error" class="hint err">{{ error }}</div>
          <img v-else-if="src" :src="src" :alt="title || '签卡大图'" />
        </div>
      </div>
    </div>
  </teleport>
</template>

<script setup lang="ts">
// 签卡大图预览：点开时才去后端取原图（base64），避免列表页一次拉几十张图。
import { onBeforeUnmount, ref, watch } from "vue";
import { cardDataUrl } from "../api";

const props = withDefaults(
  defineProps<{ show: boolean; uid: string; date: string; title?: string }>(),
  { title: "" }
);
const emit = defineEmits(["update:show"]);

const src = ref("");
const loading = ref(false);
const error = ref("");
let seq = 0;

async function load() {
  const mine = ++seq;
  src.value = "";
  error.value = "";
  if (!props.uid || !props.date) {
    error.value = "缺少图卡标识";
    return;
  }
  loading.value = true;
  try {
    const url = await cardDataUrl(props.uid, props.date, false);
    if (mine === seq) src.value = url;
  } catch (e: any) {
    if (mine === seq) error.value = "加载图卡失败：" + (e?.message || e);
  } finally {
    if (mine === seq) loading.value = false;
  }
}

watch(
  () => [props.show, props.uid, props.date] as const,
  () => {
    if (props.show) load();
    else seq++;
  }
);

function close() {
  emit("update:show", false);
}

function onKey(e: KeyboardEvent) {
  if (e.key === "Escape" && props.show) close();
}
window.addEventListener("keydown", onKey);
onBeforeUnmount(() => window.removeEventListener("keydown", onKey));
</script>

<style scoped>
.msw-lightbox {
  position: fixed;
  inset: 0;
  z-index: 3000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgba(12, 10, 20, 0.72);
}
.box {
  max-width: 92vw;
  max-height: 92vh;
  display: flex;
  flex-direction: column;
  background: var(--msw-panel, #fff);
  border: 1px solid var(--msw-line, #eeecf2);
  border-radius: 14px;
  overflow: hidden;
  box-shadow: 0 18px 60px rgba(0, 0, 0, 0.35);
}
.bar {
  display: flex;
  align-items: center;
  gap: 20px;
  justify-content: space-between;
  padding: 9px 14px;
  font-size: 13px;
  border-bottom: 1px solid var(--msw-line, #eeecf2);
}
.close {
  border: 0;
  background: transparent;
  color: var(--msw-sub, #9696a8);
  font-size: 16px;
  cursor: pointer;
}
.close:hover {
  color: var(--msw-accent, #e86a8a);
}
.stage {
  min-width: 280px;
  min-height: 180px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
  background: rgba(120, 100, 140, 0.06);
}
.stage img {
  display: block;
  max-width: 88vw;
  max-height: 80vh;
  object-fit: contain;
  border-radius: 8px;
}
.hint {
  color: var(--msw-sub, #9696a8);
  font-size: 13px;
  padding: 40px 20px;
}
.hint.err {
  color: #c05656;
}
</style>
