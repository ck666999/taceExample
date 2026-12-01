<script setup lang="ts">
import { api, streamChat } from "@ejqw/api-client";
import type { ChatMode, Citation, Conversation, FeedbackType } from "@ejqw/api-client";
import { ElMessage, ElMessageBox } from "element-plus";
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

interface ChatMessage {
  id: number | null;
  role: "user" | "assistant";
  content: string;
  intent: string | null;
  citations: Citation[];
  blocked: boolean;
  followUps: string[];
  feedback: FeedbackType | null;
}

const conversations = ref<Conversation[]>([]);
const activeId = ref<number | null>(null);
const messages = ref<ChatMessage[]>([]);
const input = ref("");
const sending = ref(false);
const loading = ref(false);
const mode = ref<ChatMode>("GUIDED");
const subject = ref("");
const grade = ref("");
const suggestions = ref<string[]>([]);
const messageBox = ref<HTMLElement | null>(null);
let controller: AbortController | null = null;
let suggestTimer: number | undefined;

onMounted(() => {
  void loadConversations();
});

onBeforeUnmount(() => {
  controller?.abort();
  window.clearTimeout(suggestTimer);
});

watch(input, (value) => {
  window.clearTimeout(suggestTimer);
  const text = value.trim();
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
});

async function loadConversations(): Promise<void> {
  try {
    const data = await api.xoe.conversations({ page: 1, page_size: 50 });
    conversations.value = data.list;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "会话列表加载失败");
  }
}

async function openConversation(id: number): Promise<void> {
  if (sending.value) return;
  loading.value = true;
  activeId.value = id;
  try {
    const data = await api.xoe.messages(id, { page: 1, page_size: 100 });
    messages.value = [...data.list].reverse().map((item) => ({
      id: item.id,
      role: item.role === "user" ? "user" : "assistant",
      content: item.content,
      intent: item.intent,
      citations: item.citations ?? [],
      blocked: item.blocked,
      followUps: [],
      feedback: null,
    }));
    await scrollToBottom();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "消息加载失败");
  } finally {
    loading.value = false;
  }
}

function newConversation(): void {
  if (sending.value) return;
  activeId.value = null;
  messages.value = [];
  suggestions.value = [];
  input.value = "";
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
    intent: null,
    citations: [],
    blocked: false,
    followUps: [],
    feedback: null,
  });
  const assistant: ChatMessage = {
    id: null,
    role: "assistant",
    content: "",
    intent: null,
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
        conversation_id: activeId.value,
        message: text,
        mode: mode.value,
        subject: subject.value.trim() || null,
        grade: grade.value.trim() || null,
      },
      (event) => {
        void handleEvent(event.type, event.data, assistant);
      },
      controller.signal,
    );
  } catch (error) {
    if (!(error instanceof DOMException && error.name === "AbortError")) {
      ElMessage.error(error instanceof Error ? error.message : "对话失败");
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
    const conversationId = Number(data.conversation_id ?? 0);
    if (conversationId) activeId.value = conversationId;
    assistant.id = Number(data.message_id ?? 0) || null;
    void loadConversations();
  } else if (type === "intent") {
    assistant.intent = String(data.intent ?? "");
  } else if (type === "token") {
    assistant.content += String(data.text ?? "");
    await scrollToBottom();
  } else if (type === "blocked") {
    assistant.content = "";
    assistant.blocked = true;
    ElMessage.warning(String(data.message ?? "内容已拦截"));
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

function useSuggestion(text: string): void {
  input.value = text;
  suggestions.value = [];
}

async function sendFeedback(message: ChatMessage, type: FeedbackType): Promise<void> {
  if (!message.id || message.feedback) return;
  let correction: string | undefined;
  if (type === "CORRECTION") {
    try {
      const result = await ElMessageBox.prompt("请填写你认为正确的回答", "纠错反馈", {
        inputType: "textarea",
        inputValidator: (value) => (value.trim() ? true : "内容不能为空"),
      });
      correction = result.value.trim();
    } catch {
      return;
    }
  }
  try {
    await api.xoe.feedback(message.id, { type, correction });
    message.feedback = type;
    ElMessage.success("反馈已提交");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "反馈提交失败");
  }
}

async function scrollToBottom(): Promise<void> {
  await nextTick();
  const el = messageBox.value;
  if (el) el.scrollTop = el.scrollHeight;
}

function intentLabel(intent: string | null): string {
  const labels: Record<string, string> = {
    GENERATE: "出题",
    GRADE: "批改",
    EXPLAIN: "讲解",
    SUPPORT: "支持",
  };
  return intent ? labels[intent] ?? intent : "";
}
</script>

<template>
  <div class="xoe-page">
    <el-card shadow="never" class="conversation-card">
      <template #header>
        <div class="side-header">
          <span class="title">会话</span>
          <el-button size="small" type="primary" @click="newConversation">新建</el-button>
        </div>
      </template>
      <el-scrollbar class="conversation-list">
        <div
          v-for="item in conversations"
          :key="item.id"
          class="conversation-item"
          :class="{ active: item.id === activeId }"
          @click="openConversation(item.id)"
        >
          <div class="conv-title">{{ item.title || "新的对话" }}</div>
          <div class="conv-meta">{{ intentLabel(item.last_intent) }}</div>
        </div>
        <el-empty v-if="!conversations.length" description="暂无会话" :image-size="60" />
      </el-scrollbar>
    </el-card>

    <el-card shadow="never" class="chat-card">
      <template #header>
        <div class="chat-header">
          <div>
            <div class="title">智教小E · 教学答疑</div>
            <div class="meta">默认引导式作答，不直接代写；可切换直接回答</div>
          </div>
          <div class="settings">
            <el-radio-group v-model="mode" size="small">
              <el-radio-button value="GUIDED">引导</el-radio-button>
              <el-radio-button value="DIRECT">直答</el-radio-button>
            </el-radio-group>
            <el-input v-model="subject" size="small" placeholder="学科 MATH" class="setting-input" />
            <el-input v-model="grade" size="small" placeholder="年级 C2" class="setting-input" />
          </div>
        </div>
      </template>

      <div ref="messageBox" v-loading="loading" class="message-box">
        <el-empty v-if="!messages.length" description="输入一个教学问题，开始与小E对话" />
        <div
          v-for="(message, index) in messages"
          :key="`${message.id ?? 'local'}-${index}`"
          class="message"
          :class="message.role"
        >
          <div class="bubble">
            <div v-if="message.blocked" class="blocked">该内容已被安全策略拦截</div>
            <template v-else>
              <div class="content">{{ message.content || (sending && message.role === 'assistant' ? "思考中…" : "") }}</div>
              <div v-if="message.citations.length" class="citations">
                <div v-for="(citation, i) in message.citations" :key="i" class="citation">
                  <el-tag size="small" type="info">{{ citation.type }}</el-tag>
                  <span class="citation-title">{{ citation.title }}</span>
                  <span class="citation-loc">{{ citation.location }}</span>
                  <span class="citation-snippet">{{ citation.snippet }}</span>
                </div>
              </div>
            </template>
          </div>
          <div v-if="message.role === 'assistant' && message.id" class="message-actions">
            <el-tag v-if="message.intent" size="small">{{ intentLabel(message.intent) }}</el-tag>
            <el-button
              v-if="!message.feedback"
              link
              size="small"
              type="success"
              @click="sendFeedback(message, 'ACCURATE')"
            >
              准确
            </el-button>
            <el-button
              v-if="!message.feedback"
              link
              size="small"
              type="danger"
              @click="sendFeedback(message, 'INACCURATE')"
            >
              不准确
            </el-button>
            <el-button
              v-if="!message.feedback"
              link
              size="small"
              @click="sendFeedback(message, 'CORRECTION')"
            >
              纠错
            </el-button>
            <el-tag v-if="message.feedback" size="small" type="success">已反馈</el-tag>
            <el-button
              v-for="followUp in message.followUps"
              :key="followUp"
              link
              size="small"
              type="primary"
              @click="useSuggestion(followUp)"
            >
              {{ followUp }}
            </el-button>
          </div>
        </div>
      </div>

      <div class="composer">
        <div v-if="suggestions.length" class="suggestions">
          <el-tag
            v-for="item in suggestions"
            :key="item"
            class="suggestion"
            @click="useSuggestion(item)"
          >
            {{ item }}
          </el-tag>
        </div>
        <el-input
          v-model="input"
          type="textarea"
          :rows="3"
          resize="none"
          maxlength="4000"
          placeholder="例如：这道题为什么这样做？"
          @keydown.enter.exact.prevent="send"
        />
        <div class="composer-actions">
          <span class="hint">Enter 发送，Shift+Enter 换行</span>
          <el-button v-if="sending" @click="stop">停止生成</el-button>
          <el-button type="primary" :loading="sending" @click="send">发送</el-button>
        </div>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.xoe-page {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 16px;
  height: calc(100vh - 112px);
}
.conversation-card,
.chat-card {
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.conversation-card :deep(.el-card__body),
.chat-card :deep(.el-card__body) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}
.side-header,
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.title {
  font-weight: 600;
}
.meta {
  margin-top: 4px;
  color: #909399;
  font-size: 12px;
}
.settings {
  display: flex;
  align-items: center;
  gap: 8px;
}
.setting-input {
  width: 110px;
}
.conversation-list {
  flex: 1;
}
.conversation-item {
  padding: 10px 12px;
  border-radius: 6px;
  cursor: pointer;
}
.conversation-item:hover,
.conversation-item.active {
  background: #f0f2f5;
}
.conv-title {
  overflow: hidden;
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.conv-meta {
  margin-top: 4px;
  color: #909399;
  font-size: 12px;
}
.message-box {
  flex: 1;
  overflow-y: auto;
  padding: 8px 4px;
}
.message {
  display: flex;
  flex-direction: column;
  margin-bottom: 16px;
}
.message.user {
  align-items: flex-end;
}
.bubble {
  max-width: 78%;
  padding: 10px 14px;
  border-radius: 10px;
  background: #f5f7fa;
  color: #303133;
  line-height: 1.7;
}
.message.user .bubble {
  background: #409eff;
  color: #fff;
}
.content {
  white-space: pre-wrap;
  word-break: break-word;
}
.blocked {
  color: #f56c6c;
}
.citations {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed #dcdfe6;
}
.citation {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  color: #606266;
  font-size: 12px;
}
.citation-title {
  font-weight: 600;
}
.citation-loc,
.citation-snippet {
  color: #909399;
}
.message-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-top: 6px;
}
.composer {
  border-top: 1px solid #ebeef5;
  padding-top: 12px;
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
.composer-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 8px;
}
.hint {
  margin-right: auto;
  color: #909399;
  font-size: 12px;
}
@media (max-width: 1100px) {
  .xoe-page {
    grid-template-columns: 1fr;
    height: auto;
  }
  .conversation-list {
    max-height: 180px;
  }
}
</style>
