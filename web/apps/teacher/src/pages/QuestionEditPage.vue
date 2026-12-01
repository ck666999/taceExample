<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { QuestionCreate, QuestionType } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { computed, onMounted, reactive } from "vue";
import { useRoute, useRouter } from "vue-router";

import { useKnowledgeStore } from "../stores/knowledge";

interface EditableOption {
  key: string;
  content: string;
  is_correct: boolean;
}

const route = useRoute();
const router = useRouter();
const knowledge = useKnowledgeStore();
const editing = computed(() => Boolean(route.params.id));
const isChoice = computed(() => form.type === "SINGLE" || form.type === "MULTI");

const form = reactive({
  stem: "",
  answer: "",
  analysis: "",
  grade: "C2",
  subject: "MATH",
  type: "SINGLE" as QuestionType,
  difficulty: 0.5,
  options: [
    { key: "A", content: "", is_correct: false },
    { key: "B", content: "", is_correct: false },
  ] as EditableOption[],
  kp_ids: [] as number[],
});

const typeOptions = [
  { value: "SINGLE", label: "单选" },
  { value: "MULTI", label: "多选" },
  { value: "JUDGE", label: "判断" },
  { value: "FILL", label: "填空" },
  { value: "SHORT", label: "简答" },
  { value: "CALC", label: "计算" },
];

onMounted(async () => {
  await knowledge.fetch();
  if (!editing.value) return;
  const question = await api.questions.get(Number(route.params.id));
  form.stem = question.stem;
  form.answer = question.answer;
  form.analysis = question.analysis ?? "";
  form.grade = question.grade;
  form.subject = question.subject;
  form.type = question.type;
  form.difficulty = question.difficulty;
  form.kp_ids = [...question.kp_ids];
  form.options = question.options.map((option) => ({
    key: option.key,
    content: option.content,
    is_correct: question.answer.toUpperCase().includes(option.key.toUpperCase()),
  }));
});

function addOption(): void {
  const key = String.fromCharCode(65 + form.options.length);
  form.options.push({ key, content: "", is_correct: false });
}

function removeOption(index: number): void {
  form.options.splice(index, 1);
}

function onCorrectChange(current: EditableOption): void {
  if (form.type === "SINGLE" && current.is_correct) {
    for (const option of form.options) {
      if (option !== current) option.is_correct = false;
    }
  }
  const keys = form.options
    .filter((option) => option.is_correct)
    .map((option) => option.key.toUpperCase())
    .sort();
  if (keys.length) form.answer = keys.join(",");
}

async function submit(): Promise<void> {
  if (!form.stem.trim()) {
    ElMessage.warning("请填写题干");
    return;
  }
  if (!form.answer.trim()) {
    ElMessage.warning("请填写答案");
    return;
  }
  if (!form.kp_ids.length) {
    ElMessage.warning("请至少选择一个知识点");
    return;
  }
  const options = isChoice.value
    ? form.options
        .filter((option) => option.content.trim())
        .map((option) => ({
          key: option.key.trim().toUpperCase(),
          content: option.content.trim(),
          is_correct: option.is_correct,
        }))
    : [];
  const payload: QuestionCreate = {
    stem: form.stem.trim(),
    answer: form.answer.trim(),
    analysis: form.analysis.trim() || null,
    grade: form.grade.trim(),
    subject: form.subject.trim(),
    type: form.type,
    difficulty: form.difficulty,
    options,
    kp_ids: form.kp_ids,
  };

  try {
    if (editing.value) {
      const created = await api.questions.update(Number(route.params.id), payload);
      ElMessage.success("已保存，并生成新的题目版本");
      await router.replace(`/questions/${created.id}`);
      return;
    }
    const created = await api.questions.create(payload);
    ElMessage.success("已创建");
    await router.replace(`/questions/${created.id}`);
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "保存失败");
  }
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <span class="title">{{ editing ? "编辑题目（保存后生成新版本）" : "新建题目" }}</span>
        <el-button @click="router.back()">返回</el-button>
      </div>
    </template>

    <el-form label-width="90px" class="form">
      <el-form-item label="题干" required>
        <el-input v-model="form.stem" type="textarea" :rows="3" placeholder="请输入题干" />
      </el-form-item>

      <el-row :gutter="16">
        <el-col :span="8">
          <el-form-item label="学科" required>
            <el-input v-model="form.subject" placeholder="如 MATH" />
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
              <el-option
                v-for="item in typeOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
        </el-col>
      </el-row>

      <el-row :gutter="16">
        <el-col :span="8">
          <el-form-item label="难度">
            <el-slider v-model="form.difficulty" :min="0" :max="1" :step="0.05" show-input />
          </el-form-item>
        </el-col>
        <el-col :span="16">
          <el-form-item label="知识点" required>
            <el-select
              v-model="form.kp_ids"
              multiple
              filterable
              placeholder="选择知识点"
              style="width: 100%"
            >
              <el-option
                v-for="point in knowledge.items"
                :key="point.id"
                :label="`${point.name}（${point.subject}）`"
                :value="point.id"
              />
            </el-select>
          </el-form-item>
        </el-col>
      </el-row>

      <el-form-item v-if="isChoice" label="选项">
        <div class="options">
          <div v-for="(option, index) in form.options" :key="index" class="option-row">
            <el-input v-model="option.key" class="option-key" placeholder="A" />
            <el-input v-model="option.content" placeholder="选项内容" />
            <el-checkbox v-model="option.is_correct" @change="onCorrectChange(option)">
              正确
            </el-checkbox>
            <el-button link type="danger" @click="removeOption(index)">删除</el-button>
          </div>
          <el-button @click="addOption">添加选项</el-button>
        </div>
      </el-form-item>

      <el-form-item label="答案" required>
        <el-input v-model="form.answer" placeholder="选择题可勾选正确项自动生成，如 B 或 A,C" />
      </el-form-item>

      <el-form-item label="解析">
        <el-input v-model="form.analysis" type="textarea" :rows="4" placeholder="可选" />
      </el-form-item>

      <el-form-item>
        <el-button type="primary" @click="submit">保存</el-button>
        <el-button @click="router.push('/questions')">取消</el-button>
      </el-form-item>
    </el-form>
  </el-card>
</template>

<style scoped>
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.title {
  font-weight: 600;
}
.form {
  max-width: 980px;
}
.options {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.option-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.option-key {
  width: 72px;
}
</style>
