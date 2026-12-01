<script setup lang="ts">
import { api, streamChat } from "@ejqw/api-client";
import type { ChatMode, Citation, DailyReport, FeedbackType } from "@ejqw/api-client";
import { showToast } from "vant";
import { nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";

interface ChatMessage {
  id: number | null;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  blocked: boolean;
  followUps: string[];
  feedback: FeedbackType | null;
}

const router = useRouter();
const messages = ref<ChatMessage[]>([]);
const input = ref("");
const sending = ref(false);
const loading = ref(false);
const conversationId = ref<number | null>(null);
const mode = ref<ChatMode>("GUIDED");
const suggestions = ref<string[]>([]);
const showReport = ref(false);
const report = ref<DailyReport | null>(null);
const reportLoading = ref(false);
const scrollRef = ref<HTMLElement | null>(null);
let controller: AbortController | null = null;
let suggestTimer: number | undefined;

onMounted(() => {
  void initialize();
});

onBeforeUnmount(() => {
  controller?.abort();
  window.clearTimeout(suggestTimer);
});

async function initialize(): Promise<void> {
  loading.value = true;
  try {
    const list = await api.xoe.conversations({ page: 1, page_size: 1 });
    if (list.list.length) {
      await openConversation(list.list[0].id);
    } else {
      suggestions.value = [
        "这道题为什么这样做？",
        "帮我看看这道题错在哪",
        "给我出一道同类题",
      ];
    }
  } catch (error) {
    showToast(error instanceof Error ? error.message : "会话加载失败");
  } finally {
    loading.value = false;
  }
}

async function openConversation(id: number): Promise<void> {
  conversationId.value = id;
  const data = await api.xoe.messages(id, { page: 1, page_size: 50 });
  messages.value = [...data.list].reverse().map((item) => ({
    id: item.id,
    role: item.role === "user" ? "user" : "assistant",
    content: item.content,
    citations: item.citations ?? [],
    blocked: item.blocked,
    followUps: [],
    feedback: null,
  }));
  await scrollToBottom();
}

function newConversation(): void {
  if (sending.value) return;
  conversationId.value = null;
  messages.value = [];
  suggestions.value = [
    "这道题为什么这样做？",
    "帮我看看这道题错在哪",
    "给我出一道同类题",
  ];
}

function onInput(value: string | number): void {
  input.value = String(value);
  window.clearTimeout(suggestTimer);
  const text = input.value.trim();
  if (text.length < 2) {
    suggestions.value = [];
    return;
  }
  suggestTimer = window.setTimeout(async () => {
    try {
      suggestions.value = (await api.xoe.suggest(text)).items;
    } catch {
      suggestions.value = [];
    }
  }, 300);
}

async function send(): Promise<void> {
  const text = input.value.trim();
  if (!text || sending.value) return;
  input.value = "";
  suggestions.value = [];

  messages.value.push({
    id: null,
    role: "user",
    content: text,
    citations: [],
    blocked: false,
    followUps: [],
    feedback: null,
  });
  const assistant: ChatMessage = {
    id: null,
    role: "assistant",
    content: "",
    citations: [],
    blocked: false,
    followUps: [],
    feedback: null,
  };
  messages.value.push(assistant);
  sending.value = true;
  controller = new AbortController();
  await scrollToBottom();

  try {
    await streamChat(
      {
        conversation_id: conversationId.value,
        message: text,
        mode: mode.value,
      },
      (event) => {
        void handleEvent(event.type, event.data, assistant);
      },
      controller.signal,
    );
  } catch (error) {
    if (!(error instanceof DOMException && error.name === "AbortError")) {
      showToast(error instanceof Error ? error.message : "对话失败");
    }
    if (!assistant.content) assistant.blocked = true;
  } finally {
    if (!assistant.content && !assistant.blocked) {
      messages.value = messages.value.filter((item) => item !== assistant);
    }
    sending.value = false;
    controller = null;
    await scrollToBottom();
  }
}

async function handleEvent(
  type: string,
  raw: string,
  assistant: ChatMessage,
): Promise<void> {
  let data: Record<string, unknown> = {};
  try {
    data = JSON.parse(raw) as Record<string, unknown>;
  } catch {
    data = {};
  }
  if (type === "meta") {
    const id = Number(data.conversation_id ?? 0);
    if (id) conversationId.value = id;
    assistant.id = Number(data.message_id ?? 0) || null;
  } else if (type === "token") {
    assistant.content += String(data.text ?? "");
    await scrollToBottom();
  } else if (type === "blocked") {
    assistant.content = "";
    assistant.blocked = true;
    showToast(String(data.message ?? "内容已拦截"));
  } else if (type === "done") {
    if (assistant.id) {
      try {
        assistant.followUps = (await api.xoe.followUps(assistant.id)).items;
      } catch {
        assistant.followUps = [];
      }
    }
  }
}

function stop(): void {
  controller?.abort();
}

function toggleMode(): void {
  mode.value = mode.value === "GUIDED" ? "DIRECT" : "GUIDED";
}

function useSuggestion(text: string): void {
  input.value = text;
  suggestions.value = [];
  void send();
}

async function sendFeedback(message: ChatMessage, type: FeedbackType): Promise<void> {
  if (!message.id || message.feedback) return;
  try {
    await api.xoe.feedback(message.id, { type });
    message.feedback = type;
    showToast("感谢反馈");
  } catch (error) {
    showToast(error instanceof Error ? error.message : "反馈失败");
  }
}

async function openReport(): Promise<void> {
  showReport.value = true;
  if (report.value) return;
  reportLoading.value = true;
  try {
    report.value = await api.xoe.dailyReport();
  } catch (error) {
    showToast(error instanceof Error ? error.message : "日报加载失败");
  } finally {
    reportLoading.value = false;
  }
}

async function scrollToBottom(): Promise<void> {
  await nextTick();
  const el = scrollRef.value;
  if (el) el.scrollTop = el.scrollHeight;
}
</script>

<template>
  <div class="shell">
    <van-nav-bar title="智教小E" left-arrow @click-left="router.push('/s/exams')">
      <template #right>
        <span class="nav-action" @click="openReport">今日日报</span>
      </template>
    </van-nav-bar>

    <div class="toolbar">
      <van-tag plain type="primary" class="mode-tag" @click="toggleMode">
        {{ mode === "GUIDED" ? "引导模式" : "直答模式" }}
      </van-tag>
      <van-button size="mini" plain type="primary" @click="newConversation">新对话</van-button>
    </div>

    <div ref="scrollRef" class="messages">
      <div v-if="loading" class="loading"><van-loading /></div>
      <van-empty v-else-if="!messages.length" description="问点什么吧，小E会一步步带你思考" />
      <div
        v-for="(message, index) in messages"
        :key="`${message.id ?? 'local'}-${index}`"
        class="message"
        :class="message.role"
      >
        <div class="bubble">
          <div v-if="message.blocked" class="blocked">该内容已被安全策略拦截</div>
          <template v-else>
            <div class="content">
              {{ message.content || (sending && message.role === "assistant" ? "思考中…" : "") }}
            </div>
            <div v-if="message.citations.length" class="citations">
              <div v-for="(citation, i) in message.citations" :key="i" class="citation">
                {{ citation.type }} · {{ citation.title }} {{ citation.location }}
              </div>
            </div>
          </template>
        </div>
        <div v-if="message.role === 'assistant' && message.id" class="actions">
          <van-button
            v-if="!message.feedback"
            size="mini"
            plain
            type="success"
            @click="sendFeedback(message, 'ACCURATE')"
          >
            有帮助
          </van-button>
          <van-button
            v-if="!message.feedback"
            size="mini"
            plain
            type="danger"
            @click="sendFeedback(message, 'INACCURATE')"
          >
            没帮助
          </van-button>
          <span v-if="message.feedback" class="fed">已反馈</span>
          <van-tag
            v-for="followUp in message.followUps"
            :key="followUp"
            plain
            type="primary"
            class="follow-up"
            @click="input = followUp"
          >
            {{ followUp }}
          </van-tag>
        </div>
      </div>
    </div>

    <div class="composer">
      <div v-if="suggestions.length" class="suggestions">
        <van-tag
          v-for="item in suggestions"
          :key="item"
          class="suggestion"
          size="medium"
          @click="useSuggestion(item)"
        >
          {{ item }}
        </van-tag>
      </div>
      <div class="input-row">
        <van-field
          :model-value="input"
          type="textarea"
          rows="2"
          autosize
          maxlength="4000"
          placeholder="输入你的问题…"
          class="input"
          @update:model-value="onInput"
        />
        <van-button v-if="sending" size="small" plain @click="stop">停止</van-button>
        <van-button v-else size="small" type="primary" :disabled="!input.trim()" @click="send">
          发送
        </van-button>
      </div>
    </div>

    <van-popup v-model:show="showReport" position="bottom" round class="report-popup">
      <div class="report">
        <div class="report-title">今日学习日报</div>
        <div v-if="reportLoading" class="loading"><van-loading /></div>
        <template v-else-if="report">
          <van-cell title="完成练习" :value="`${report.practice_count} 道`" />
          <van-cell title="正确率" :value="`${Math.round(report.correct_rate * 100)}%`" />
          <van-cell
            v-if="report.mood_summary"
            title="心情记录"
            :value="report.mood_summary"
          />
          <div v-if="report.weak_points.length" class="report-block">
            <div class="report-label">薄弱知识点</div>
            <div class="report-tags">
              <van-tag v-for="point in report.weak_points" :key="point" type="warning" plain>
                {{ point }}
              </van-tag>
            </div>
          </div>
          <div class="report-block">
            <div class="report-label">今日亮点</div>
            <ul class="highlights">
              <li v-for="item in report.highlights" :key="item">{{ item }}</li>
            </ul>
          </div>
        </template>
      </div>
    </van-popup>
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #f7f8fa;
}
.nav-action {
  color: #1989fa;
  font-size: 13px;
}
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  background: #fff;
  border-bottom: 1px solid #ebedf0;
}
.mode-tag {
  cursor: pointer;
}
.messages {
  flex: 1;
  overflow-y: auto;
  padding: 12px;
}
.loading {
  display: flex;
  justify-content: center;
  padding: 32px;
}
.message {
  display: flex;
  flex-direction: column;
  margin-bottom: 14px;
}
.message.user {
  align-items: flex-end;
}
.bubble {
  max-width: 82%;
  padding: 10px 12px;
  border-radius: 10px;
  background: #fff;
  color: #323233;
  line-height: 1.7;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
}
.message.user .bubble {
  background: #1989fa;
  color: #fff;
}
.content {
  white-space: pre-wrap;
  word-break: break-word;
}
.blocked {
  color: #ee0a24;
}
.citations {
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px dashed #ebedf0;
  color: #969799;
  font-size: 12px;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
}
.fed {
  color: #969799;
  font-size: 12px;
}
.follow-up {
  cursor: pointer;
}
.composer {
  padding: 8px 12px calc(8px + env(safe-area-inset-bottom));
  background: #fff;
  border-top: 1px solid #ebedf0;
}
.suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}
.suggestion {
  cursor: pointer;
}
.input-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}
.input {
  flex: 1;
  padding: 6px 8px;
  background: #f7f8fa;
  border-radius: 8px;
}
.report {
  padding: 16px;
  max-height: 70vh;
  overflow-y: auto;
}
.report-title {
  margin-bottom: 12px;
  font-size: 16px;
  font-weight: 600;
}
.report-block {
  padding: 12px 16px 0;
}
.report-label {
  margin-bottom: 8px;
  color: #969799;
  font-size: 12px;
}
.report-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.highlights {
  margin: 0;
  padding-left: 18px;
  color: #323233;
  line-height: 1.8;
}
</style>
