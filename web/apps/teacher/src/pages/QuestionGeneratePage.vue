<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { QuestionGenerateRequest, QuestionType, Task } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { useKnowledgeStore } from "../stores/knowledge";

interface GenerationResult {
  created: number;
  questionIds: number[];
}

const router = useRouter();
const knowledge = useKnowledgeStore();
const form = reactive({
  grade: "C2",
  subject: "MATH",
  type: "SINGLE" as QuestionType,
  difficulty: 0.5,
  kp_ids: [] as number[],
  count: 3,
});
const typeOptions: Array<{ value: QuestionType; label: string }> = [
  { value: "SINGLE", label: "单选" },
  { value: "MULTI", label: "多选" },
  { value: "JUDGE", label: "判断" },
  { value: "FILL", label: "填空" },
  { value: "SHORT", label: "简答" },
  { value: "CALC", label: "计算" },
];
const submitting = ref(false);
const taskId = ref<number | null>(null);
const taskStatus = ref<Task["status"] | "">("");
const errorMessage = ref("");
const result = ref<GenerationResult | null>(null);
let timer: ReturnType<typeof setInterval> | null = null;

const knowledgeOptions = computed(() =>
  knowledge.items.filter((item) => !form.subject || item.subject === form.subject),
);

onMounted(async () => {
  try {
    await knowledge.fetch();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "知识点加载失败");
  }
});
onUnmounted(stopPolling);

function stopPolling(): void {
  if (timer) {
    clearInterval(timer);
    timer = null;
  }
}

function applyTask(task: Task): void {
  taskStatus.value = task.status;
  if (!["SUCCESS", "FAILED", "CANCELED"].includes(task.status)) return;
  stopPolling();
  submitting.value = false;
  if (task.status === "SUCCESS") {
    const raw = task.result_json ?? {};
    result.value = {
      created: Number(raw.created ?? 0),
      questionIds: Array.isArray(raw.question_ids)
        ? raw.question_ids.map(Number).filter(Number.isInteger)
        : [],
    };
    ElMessage.success(`已生成 ${result.value.created} 道题目，均为待审核草稿`);
  } else {
    errorMessage.value = task.error_msg ?? (task.status === "CANCELED" ? "任务已取消" : "生成失败");
    ElMessage.error(errorMessage.value);
  }
}

async function refreshTask(): Promise<void> {
  if (taskId.value === null) return;
  applyTask(await api.tasks.get(taskId.value));
}

async function startGenerate(): Promise<void> {
  if (!form.grade.trim() || !form.subject.trim() || !form.kp_ids.length) {
    ElMessage.warning("请填写年级、学科并至少选择一个知识点");
    return;
  }
  stopPolling();
  submitting.value = true;
  result.value = null;
  errorMessage.value = "";
  const payload: QuestionGenerateRequest = {
    mode: "PARAM",
    grade: form.grade.trim(),
    subject: form.subject.trim(),
    type: form.type,
    difficulty: form.difficulty,
    kp_ids: [...form.kp_ids],
    count: form.count,
    async: true,
  };
  try {
    const task = await api.questions.generate(payload, crypto.randomUUID());
    taskId.value = task.task_id;
    taskStatus.value = task.status;
    await refreshTask();
    if (["PENDING", "RUNNING"].includes(taskStatus.value)) {
      timer = setInterval(() => {
        refreshTask().catch((error) => {
          stopPolling();
          submitting.value = false;
          ElMessage.error(error instanceof Error ? error.message : "任务状态查询失败");
        });
      }, 800);
    }
  } catch (error) {
    submitting.value = false;
    ElMessage.error(error instanceof Error ? error.message : "AI 出题失败");
  }
}
</script>

<template>
  <div class="page">
    <el-card shadow="never">
      <template #header>
        <div class="header">
          <div>
            <div class="title">AI 出题</div>
            <div class="subtitle">按参数生成题干、答案、解析和知识点标签，入库后需人工审核。</div>
          </div>
          <el-button @click="router.push('/questions')">返回题库</el-button>
        </div>
      </template>

      <el-form label-width="90px" class="form">
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="学科" required>
              <el-input v-model="form.subject" placeholder="如 MATH" @change="form.kp_ids = []" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="年级" required>
              <el-input v-model="form.grade" placeholder="如 C2" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="题型" required>
              <el-select v-model="form.type" style="width: 100%">
                <el-option v-for="item in typeOptions" :key="item.value" :label="item.label" :value="item.value" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="知识点" required>
          <el-select v-model="form.kp_ids" multiple filterable placeholder="选择知识点" style="width: 100%">
            <el-option
              v-for="point in knowledgeOptions"
              :key="point.id"
              :label="`${point.name}（${point.code}）`"
              :value="point.id"
            />
          </el-select>
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="16">
            <el-form-item label="难度">
              <el-slider v-model="form.difficulty" :min="0" :max="1" :step="0.05" show-input />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="数量" required>
              <el-input-number v-model="form.count" :min="1" :max="20" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item>
          <el-button type="primary" :loading="submitting" @click="startGenerate">
            {{ submitting ? "正在生成" : "开始生成" }}
          </el-button>
          <span class="hint">每次点击都会创建独立任务，同一提交标识只用于防止重复创建。</span>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card v-if="taskId !== null" shadow="never">
      <template #header>
        <div class="header">
          <span class="title">生成任务 #{{ taskId }}</span>
          <el-tag :type="taskStatus === 'SUCCESS' ? 'success' : taskStatus === 'FAILED' ? 'danger' : 'warning'">
            {{ taskStatus }}
          </el-tag>
        </div>
      </template>
      <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" />
      <template v-else-if="result">
        <el-result icon="success" title="生成完成" :sub-title="`本次入库 ${result.created} 道题`" />
        <div class="question-links">
          <el-button
            v-for="id in result.questionIds"
            :key="id"
            type="primary"
            plain
            @click="router.push(`/questions/${id}`)"
          >
            查看题目 #{{ id }}
          </el-button>
        </div>
      </template>
      <el-skeleton v-else :rows="3" animated />
    </el-card>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.title {
  font-weight: 600;
}
.subtitle,
.hint {
  color: #909399;
  font-size: 12px;
}
.subtitle {
  margin-top: 6px;
}
.hint {
  margin-left: 12px;
}
.form {
  max-width: 980px;
}
.question-links {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  padding-bottom: 20px;
}
</style>
