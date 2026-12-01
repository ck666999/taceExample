<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type {
  Paper,
  PaperAssembleResult,
  PaperValidation,
  Question,
  QuestionType,
} from "@ejqw/api-client";
import { ElMessage, ElMessageBox } from "element-plus";
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

interface SelectedQuestion {
  question: Question;
  score: number;
}

interface RuleForm {
  count: number;
  type: QuestionType | null;
  score: number;
  min_difficulty: number;
  max_difficulty: number;
  kpText: string;
}

const route = useRoute();
const router = useRouter();
const paperId = Number(route.params.id);
const paper = ref<Paper | null>(null);
const selected = ref<SelectedQuestion[]>([]);
const bankItems = ref<Question[]>([]);
const loading = ref(false);
const bankLoading = ref(false);
const saving = ref(false);
const validation = ref<PaperValidation | null>(null);
const bankPage = ref(1);
const bankPageSize = ref(20);
const bankTotal = ref(0);
const filters = reactive({ subject: "", grade: "", type: "", keyword: "" });
const assembleVisible = ref(false);
const assembleLoading = ref(false);
const assembleMode = ref<"REPLACE" | "APPEND">("REPLACE");
const rules = ref<RuleForm[]>([]);
const preview = ref<PaperAssembleResult | null>(null);

const typeLabels: Record<QuestionType, string> = {
  SINGLE: "单选",
  MULTI: "多选",
  JUDGE: "判断",
  FILL: "填空",
  SHORT: "简答",
  CALC: "计算",
};
const isDraft = computed(() => paper.value?.status === "DRAFT");
const totalScore = computed(() =>
  selected.value.reduce((sum, item) => sum + (Number(item.score) || 0), 0),
);
const selectedIds = computed(() => new Set(selected.value.map((item) => item.question.id)));

onMounted(() => {
  void initialize();
});

async function initialize(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.papers.get(paperId);
    paper.value = data;
    filters.subject = data.subject;
    filters.grade = data.grade;
    const rows = [...data.questions].sort((a, b) => a.sort_no - b.sort_no);
    const questions = await Promise.all(rows.map((row) => api.questions.get(row.question_id)));
    selected.value = rows.map((row, index) => ({
      question: questions[index],
      score: row.score,
    }));
    await fetchBank();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "试卷加载失败");
  } finally {
    loading.value = false;
  }
}

async function fetchBank(): Promise<void> {
  bankLoading.value = true;
  try {
    const data = await api.questions.list({
      page: bankPage.value,
      page_size: bankPageSize.value,
      subject: filters.subject || undefined,
      grade: filters.grade || undefined,
      type: filters.type || undefined,
      keyword: filters.keyword.trim() || undefined,
    });
    bankItems.value = data.list;
    bankTotal.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "题库加载失败");
  } finally {
    bankLoading.value = false;
  }
}

function searchBank(): void {
  bankPage.value = 1;
  void fetchBank();
}

function resetBank(): void {
  filters.subject = paper.value?.subject ?? "";
  filters.grade = paper.value?.grade ?? "";
  filters.type = "";
  filters.keyword = "";
  searchBank();
}

function addQuestion(question: Question): void {
  if (!isDraft.value || selectedIds.value.has(question.id)) return;
  selected.value.push({ question, score: 10 });
  validation.value = null;
}

function removeQuestion(index: number): void {
  if (!isDraft.value) return;
  selected.value.splice(index, 1);
  validation.value = null;
}

function moveQuestion(index: number, offset: -1 | 1): void {
  const target = index + offset;
  if (!isDraft.value || target < 0 || target >= selected.value.length) return;
  const [item] = selected.value.splice(index, 1);
  selected.value.splice(target, 0, item);
  validation.value = null;
}

async function persist(): Promise<boolean> {
  if (!paper.value || !isDraft.value) return true;
  if (!selected.value.length) {
    ElMessage.warning("请至少选择一道题目");
    return false;
  }
  if (selected.value.some((item) => !item.score || item.score <= 0)) {
    ElMessage.warning("每题分值必须大于 0");
    return false;
  }
  saving.value = true;
  try {
    paper.value = await api.papers.setQuestions(
      paperId,
      selected.value.map((item, index) => ({
        question_id: item.question.id,
        score: item.score,
        sort_no: index + 1,
      })),
    );
    return true;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "保存失败");
    return false;
  } finally {
    saving.value = false;
  }
}

async function save(): Promise<void> {
  if (await persist()) ElMessage.success("组卷已保存");
}

async function validatePaper(): Promise<void> {
  if (!(await persist())) return;
  try {
    validation.value = await api.papers.validate(paperId);
    if (validation.value.passed) ElMessage.success("试卷校验通过");
    else if (!validation.value.issues.some((issue) => issue.level === "ERROR")) {
      ElMessage.warning("校验通过，但有需要关注的提示");
    } else ElMessage.error("试卷存在错误，请处理后发布");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "校验失败");
  }
}

async function publishPaper(): Promise<void> {
  if (!(await persist())) return;
  try {
    const result = await api.papers.validate(paperId);
    validation.value = result;
    const errors = result.issues.filter((issue) => issue.level === "ERROR");
    if (errors.length) {
      ElMessage.error(errors.map((issue) => issue.message).join("；"));
      return;
    }
    const details = result.issues.length
      ? `校验提示：${result.issues.map((issue) => issue.message).join("；")}。仍要发布吗？`
      : "发布后将不能修改题目，确认发布吗？";
    await ElMessageBox.confirm(details, "发布试卷", { type: "warning" });
    paper.value = await api.papers.publish(paperId);
    ElMessage.success("试卷已发布");
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error instanceof Error ? error.message : "发布失败");
  }
}

async function exportPaper(): Promise<void> {
  try {
    const { blob, filename } = await api.papers.export(paperId);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
    ElMessage.success("Word 试卷已导出");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "导出失败");
  }
}

function newRule(): RuleForm {
  return {
    count: 5,
    type: "SINGLE",
    score: 5,
    min_difficulty: 0,
    max_difficulty: 1,
    kpText: "",
  };
}

function openAssemble(): void {
  if (!isDraft.value) return;
  rules.value = [newRule()];
  assembleMode.value = "REPLACE";
  preview.value = null;
  assembleVisible.value = true;
}

function addRule(): void {
  rules.value.push(newRule());
  resetPreview();
}

function removeRule(index: number): void {
  rules.value.splice(index, 1);
  resetPreview();
}

function resetPreview(): void {
  preview.value = null;
}

function assembleBody(previewFlag: boolean) {
  return {
    rules: rules.value.map((rule) => ({
      count: rule.count,
      type: rule.type,
      score: rule.score,
      min_difficulty: rule.min_difficulty,
      max_difficulty: rule.max_difficulty,
      kp_ids: rule.kpText
        .split(/[\s,，;；]+/)
        .filter(Boolean)
        .map(Number)
        .filter((id) => Number.isInteger(id) && id > 0),
    })),
    mode: assembleMode.value,
    preview: previewFlag,
  };
}

async function runPreview(): Promise<void> {
  if (!rules.value.length) {
    ElMessage.warning("请至少添加一条组卷规则");
    return;
  }
  assembleLoading.value = true;
  try {
    preview.value = await api.papers.assemble(paperId, assembleBody(true));
    if (!preview.value.question_count) ElMessage.warning("当前条件下没有可用题目");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "预览失败");
  } finally {
    assembleLoading.value = false;
  }
}

async function applyAssemble(): Promise<void> {
  if (!rules.value.length) {
    ElMessage.warning("请至少添加一条组卷规则");
    return;
  }
  const action = assembleMode.value === "REPLACE" ? "替换" : "追加";
  try {
    await ElMessageBox.confirm(`将按规则${action}当前试卷题目，确认继续？`, "规则组卷", {
      type: "warning",
    });
  } catch {
    return;
  }
  assembleLoading.value = true;
  try {
    const result = await api.papers.assemble(paperId, assembleBody(false));
    ElMessage.success(`已生成 ${result.question_count} 道题，总分 ${result.total_score}`);
    assembleVisible.value = false;
    await initialize();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "组卷失败");
  } finally {
    assembleLoading.value = false;
  }
}
</script>

<template>
  <div v-loading="loading" class="page">
    <el-card v-if="paper" shadow="never">
      <template #header>
        <div class="header">
          <div>
            <div class="title">{{ paper.name }}</div>
            <div class="meta">
              {{ paper.grade }} · {{ paper.subject }} ·
              <el-tag size="small" :type="paper.status === 'PUBLISHED' ? 'success' : 'info'">
                {{ paper.status === "DRAFT" ? "草稿" : paper.status === "PUBLISHED" ? "已发布" : "已作废" }}
              </el-tag>
            </div>
          </div>
          <div class="actions">
            <el-button @click="router.push('/papers')">返回</el-button>
            <el-button @click="exportPaper">导出 Word</el-button>
            <el-button v-if="isDraft" :loading="saving" @click="save">保存组卷</el-button>
            <el-button v-if="isDraft" @click="openAssemble">规则组卷</el-button>
            <el-button @click="validatePaper">校验试卷</el-button>
            <el-button v-if="isDraft" type="primary" :loading="saving" @click="publishPaper">
              发布试卷
            </el-button>
          </div>
        </div>
      </template>

      <el-alert
        v-if="!isDraft"
        title="非草稿试卷为只读状态，可查看、校验或导出。"
        type="info"
        :closable="false"
        class="notice"
      />
      <el-alert v-if="validation" :title="validation.passed ? '校验通过' : '校验结果'" type="warning" :closable="false">
        <div v-if="!validation.issues.length">暂未发现问题。</div>
        <div v-for="issue in validation.issues" :key="`${issue.code}-${issue.message}`" class="issue">
          <el-tag size="small" :type="issue.level === 'ERROR' ? 'danger' : issue.level === 'WARN' ? 'warning' : 'info'">
            {{ issue.level }}
          </el-tag>
          {{ issue.message }}
        </div>
      </el-alert>
    </el-card>

    <div class="workspace">
      <el-card shadow="never" class="bank">
        <template #header>
          <div class="section-header">
            <span class="title">题库选题</span>
            <span class="hint">共 {{ bankTotal }} 题 · 当前页 {{ bankItems.length }} 条</span>
          </div>
        </template>
        <el-form :inline="true" size="small">
          <el-form-item label="学科">
            <el-input v-model="filters.subject" clearable style="width: 100px" />
          </el-form-item>
          <el-form-item label="年级">
            <el-input v-model="filters.grade" clearable style="width: 90px" />
          </el-form-item>
          <el-form-item label="题型">
            <el-select v-model="filters.type" clearable placeholder="全部" style="width: 100px">
              <el-option v-for="(label, value) in typeLabels" :key="value" :label="label" :value="value" />
            </el-select>
          </el-form-item>
          <el-form-item label="题干">
            <el-input v-model="filters.keyword" clearable style="width: 160px" @keyup.enter="searchBank" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="searchBank">查询</el-button>
            <el-button @click="resetBank">重置</el-button>
          </el-form-item>
        </el-form>

        <el-table v-loading="bankLoading" :data="bankItems" border size="small">
          <el-table-column prop="id" label="ID" width="64" />
          <el-table-column prop="stem" label="题干" min-width="220" show-overflow-tooltip />
          <el-table-column label="题型" width="70">
            <template #default="{ row }">{{ typeLabels[row.type as QuestionType] }}</template>
          </el-table-column>
          <el-table-column label="难度" width="70">
            <template #default="{ row }">{{ Math.round(row.difficulty * 100) }}%</template>
          </el-table-column>
          <el-table-column label="操作" width="80" fixed="right">
            <template #default="{ row }">
              <el-button
                link
                type="primary"
                :disabled="!isDraft || selectedIds.has(row.id)"
                @click="addQuestion(row)"
              >
                {{ selectedIds.has(row.id) ? "已选" : "添加" }}
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-pagination
          v-model:current-page="bankPage"
          v-model:page-size="bankPageSize"
          class="pager"
          layout="total, prev, pager, next"
          :total="bankTotal"
          @current-change="fetchBank"
        />
      </el-card>

      <el-card shadow="never" class="selection">
        <template #header>
          <div class="section-header">
            <span class="title">已选题目（{{ selected.length }}）</span>
            <span class="score">总分 {{ totalScore.toFixed(2) }}</span>
          </div>
        </template>
        <el-empty v-if="!selected.length" description="请从左侧题库添加题目" />
        <div v-for="(item, index) in selected" :key="item.question.id" class="selected-item">
          <div class="selected-title">
            <span class="sort">{{ index + 1 }}</span>
            <span class="stem">{{ item.question.stem }}</span>
            <el-tag size="small">{{ typeLabels[item.question.type] }}</el-tag>
          </div>
          <div class="selected-tools">
            <span>分值</span>
            <el-input-number
              v-model="item.score"
              :disabled="!isDraft"
              :min="0.5"
              :max="999.99"
              :step="0.5"
              size="small"
              @change="validation = null"
            />
            <el-button link :disabled="!isDraft || index === 0" @click="moveQuestion(index, -1)">上移</el-button>
            <el-button
              link
              :disabled="!isDraft || index === selected.length - 1"
              @click="moveQuestion(index, 1)"
            >
              下移
            </el-button>
            <el-button link type="danger" :disabled="!isDraft" @click="removeQuestion(index)">移除</el-button>
          </div>
        </div>
      </el-card>
    </div>

    <el-dialog v-model="assembleVisible" title="规则组卷" width="900px">
      <el-alert
        title="仅从当前试卷学科与年级的已发布题目中随机选题；任意规则数量不足会整体失败，不会写入半批题目。"
        type="info"
        :closable="false"
        class="notice"
      />
      <el-form :inline="true">
        <el-form-item label="组卷方式">
          <el-radio-group v-model="assembleMode" @change="resetPreview">
            <el-radio value="REPLACE">替换现有题目</el-radio>
            <el-radio value="APPEND">追加到现有题目</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>

      <el-table :data="rules" border size="small">
        <el-table-column label="题型" width="120">
          <template #default="{ row }">
            <el-select v-model="row.type" clearable placeholder="不限" @change="resetPreview">
              <el-option
                v-for="(label, value) in typeLabels"
                :key="value"
                :label="label"
                :value="value"
              />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="数量" width="110">
          <template #default="{ row }">
            <el-input-number
              v-model="row.count"
              :min="1"
              :max="100"
              size="small"
              @change="resetPreview"
            />
          </template>
        </el-table-column>
        <el-table-column label="每题分值" width="120">
          <template #default="{ row }">
            <el-input-number
              v-model="row.score"
              :min="0.5"
              :max="100"
              :step="0.5"
              size="small"
              @change="resetPreview"
            />
          </template>
        </el-table-column>
        <el-table-column label="难度区间" width="200">
          <template #default="{ row }">
            <el-input-number
              v-model="row.min_difficulty"
              :min="0"
              :max="1"
              :step="0.1"
              size="small"
              controls-position="right"
              @change="resetPreview"
            />
            <span class="range-sep">-</span>
            <el-input-number
              v-model="row.max_difficulty"
              :min="0"
              :max="1"
              :step="0.1"
              size="small"
              controls-position="right"
              @change="resetPreview"
            />
          </template>
        </el-table-column>
        <el-table-column label="知识点 ID（可选）" min-width="150">
          <template #default="{ row }">
            <el-input
              v-model="row.kpText"
              size="small"
              placeholder="如 11,12"
              @input="resetPreview"
            />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="70">
          <template #default="{ $index }">
            <el-button link type="danger" @click="removeRule($index)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="assemble-actions">
        <el-button size="small" @click="addRule">添加规则</el-button>
        <el-button size="small" type="primary" :loading="assembleLoading" @click="runPreview">
          预览选题
        </el-button>
      </div>

      <el-alert
        v-if="preview"
        :title="`预览结果：${preview.question_count} 题，总分 ${preview.total_score}`"
        type="success"
        :closable="false"
        class="notice"
      />
      <el-table
        v-if="preview"
        :data="preview.items"
        border
        size="small"
        max-height="260"
        class="preview-table"
      >
        <el-table-column prop="sort_no" label="#" width="60" />
        <el-table-column prop="stem" label="题干" min-width="280" show-overflow-tooltip />
        <el-table-column label="题型" width="80">
          <template #default="{ row }">{{ typeLabels[row.type as QuestionType] }}</template>
        </el-table-column>
        <el-table-column prop="score" label="分值" width="80" />
      </el-table>

      <template #footer>
        <el-button @click="assembleVisible = false">取消</el-button>
        <el-button type="primary" :loading="assembleLoading" @click="applyAssemble">
          应用组卷
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.header,
.section-header,
.selected-title,
.selected-tools,
.actions {
  display: flex;
  align-items: center;
}
.header,
.section-header {
  justify-content: space-between;
  gap: 12px;
}
.title {
  font-weight: 600;
}
.meta,
.hint {
  color: #909399;
  font-size: 12px;
  margin-top: 6px;
}
.actions {
  flex-wrap: wrap;
  justify-content: flex-end;
}
.notice {
  margin-bottom: 12px;
}
.issue {
  margin-top: 6px;
}
.workspace {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(360px, 0.75fr);
  gap: 16px;
  align-items: start;
}
.score {
  color: #f56c6c;
  font-weight: 600;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
.assemble-actions {
  display: flex;
  gap: 8px;
  margin: 12px 0;
}
.range-sep {
  margin: 0 4px;
  color: #909399;
}
.preview-table {
  margin-top: 4px;
}
.selected-item {
  padding: 12px 0;
  border-bottom: 1px solid #ebeef5;
}
.selected-item:last-child {
  border-bottom: none;
}
.selected-title {
  align-items: flex-start;
  gap: 8px;
}
.sort {
  flex: none;
  width: 24px;
  height: 24px;
  line-height: 24px;
  text-align: center;
  border-radius: 50%;
  color: #fff;
  background: #409eff;
}
.stem {
  flex: 1;
  min-width: 0;
  line-height: 1.6;
}
.selected-tools {
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
  color: #606266;
  font-size: 12px;
}
@media (max-width: 1200px) {
  .workspace {
    grid-template-columns: 1fr;
  }
}
</style>
