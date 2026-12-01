<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Exam, ExamStatus, Paper, Participant } from "@ejqw/api-client";
import { ElMessage, ElMessageBox } from "element-plus";
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

const router = useRouter();
const items = ref<Exam[]>([]);
const publishedPapers = ref<Paper[]>([]);
const loading = ref(false);
const submitting = ref(false);
const createVisible = ref(false);
const participantVisible = ref(false);
const currentExam = ref<Exam | null>(null);
const editingExam = ref<Exam | null>(null);
const participants = ref<Participant[]>([]);
const studentIdsText = ref("");
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const filters = reactive({ status: "", keyword: "" });
const form = reactive({ paper_id: null as number | null, name: "" });
const timeRange = ref<[Date, Date] | null>(null);

const statusLabels: Record<ExamStatus, string> = {
  CREATED: "待开始",
  ONGOING: "进行中",
  FINISHED: "已结束",
  GRADED: "已出分",
};
const statusTypes: Record<ExamStatus, "info" | "warning" | "success" | "danger"> = {
  CREATED: "info",
  ONGOING: "warning",
  FINISHED: "danger",
  GRADED: "success",
};

onMounted(() => {
  void fetchExams();
});

async function fetchExams(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.exams.list({
      page: page.value,
      page_size: pageSize.value,
      status: filters.status || undefined,
      keyword: filters.keyword.trim() || undefined,
    });
    items.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "考试加载失败");
  } finally {
    loading.value = false;
  }
}

function search(): void {
  page.value = 1;
  void fetchExams();
}

function reset(): void {
  filters.status = "";
  filters.keyword = "";
  search();
}

async function openCreate(): Promise<void> {
  editingExam.value = null;
  form.paper_id = null;
  form.name = "";
  timeRange.value = null;
  createVisible.value = true;
  try {
    const data = await api.papers.list({ page: 1, page_size: 100, status: "PUBLISHED" });
    publishedPapers.value = data.list;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "已发布试卷加载失败");
  }
}

function parseServerTime(value: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:\d{2})$/.test(value);
  return new Date(hasZone ? value : `${value}Z`);
}

async function openEdit(row: Exam): Promise<void> {
  editingExam.value = row;
  form.paper_id = row.paper_id;
  form.name = row.name;
  timeRange.value =
    row.start_at && row.end_at
      ? [parseServerTime(row.start_at), parseServerTime(row.end_at)]
      : null;
  createVisible.value = true;
  try {
    const data = await api.papers.list({ page: 1, page_size: 100, status: "PUBLISHED" });
    publishedPapers.value = data.list;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "已发布试卷加载失败");
  }
}

function onPaperChange(paperId: number): void {
  if (form.name.trim()) return;
  const paper = publishedPapers.value.find((item) => item.id === paperId);
  if (paper) form.name = paper.name;
}

async function saveExam(): Promise<void> {
  if (!form.paper_id || !form.name.trim() || !timeRange.value) {
    ElMessage.warning("请选择试卷，并填写考试名称和起止时间");
    return;
  }
  submitting.value = true;
  try {
    if (editingExam.value) {
      await api.exams.update(editingExam.value.id, {
        name: form.name.trim(),
        start_at: timeRange.value[0].toISOString(),
        end_at: timeRange.value[1].toISOString(),
      });
      ElMessage.success("考试已更新");
    } else {
      await api.exams.create({
        paper_id: form.paper_id,
        name: form.name.trim(),
        start_at: timeRange.value[0].toISOString(),
        end_at: timeRange.value[1].toISOString(),
      });
      ElMessage.success("考试已创建，请设置应考名单");
    }
    createVisible.value = false;
    await fetchExams();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "保存失败");
  } finally {
    submitting.value = false;
  }
}

async function startExam(row: Exam): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认开始「${row.name}」？开始后名单不可修改。`, "开始考试", {
      type: "warning",
    });
    await api.exams.start(row.id);
    ElMessage.success("考试已开始");
    await fetchExams();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error instanceof Error ? error.message : "开始失败");
  }
}

async function finishExam(row: Exam): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认结束「${row.name}」？结束后学生不能继续作答。`, "结束考试", {
      type: "warning",
    });
    await api.exams.finish(row.id);
    ElMessage.success("考试已结束");
    await fetchExams();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error instanceof Error ? error.message : "结束失败");
  }
}

async function deleteExam(row: Exam): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认删除待开始考试「${row.name}」？`, "删除考试", {
      type: "warning",
    });
    await api.exams.remove(row.id);
    ElMessage.success("考试已删除");
    await fetchExams();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error instanceof Error ? error.message : "删除失败");
  }
}

async function openParticipants(exam: Exam): Promise<void> {
  currentExam.value = exam;
  participantVisible.value = true;
  studentIdsText.value = "";
  try {
    const data = await api.exams.participants(exam.id, { page: 1, page_size: 100 });
    participants.value = data.items;
    studentIdsText.value = data.items.map((item) => item.student_id).join(", ");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "应考名单加载失败");
  }
}

async function saveParticipants(): Promise<void> {
  if (!currentExam.value) return;
  const studentIds = [
    ...new Set(
      studentIdsText.value
        .split(/[\s,，;；]+/)
        .filter(Boolean)
        .map(Number),
    ),
  ];
  if (!studentIds.length || studentIds.some((id) => !Number.isInteger(id) || id <= 0)) {
    ElMessage.warning("请输入有效的学生 ID，多个 ID 用逗号分隔");
    return;
  }
  submitting.value = true;
  try {
    const data = await api.exams.setParticipants(currentExam.value.id, studentIds);
    participants.value = data.items;
    studentIdsText.value = data.items.map((item) => item.student_id).join(", ");
    ElMessage.success(`应考名单已保存，共 ${data.total} 人`);
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "名单保存失败");
  } finally {
    submitting.value = false;
  }
}

async function startGrading(row: Exam): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认开始对「${row.name}」阅卷？`, "开始阅卷", { type: "warning" });
    const task = await api.exams.grade(row.id);
    if (task.failed) ElMessage.warning(`阅卷完成，${task.failed} 份答卷判分失败`);
    else ElMessage.success("阅卷完成");
    await fetchExams();
    await router.push(`/exams/${row.id}/review`);
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error instanceof Error ? error.message : "阅卷失败");
  }
}

async function exportScores(row: Exam): Promise<void> {
  try {
    const { blob, filename } = await api.exams.export(row.id);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
    ElMessage.success("成绩表已导出");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "导出失败");
  }
}

function formatTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "-";
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <span class="title">考试管理</span>
        <el-button type="primary" @click="openCreate">新建考试</el-button>
      </div>
    </template>

    <el-form :inline="true" class="filters">
      <el-form-item label="状态">
        <el-select v-model="filters.status" placeholder="全部" clearable style="width: 130px">
          <el-option v-for="(label, value) in statusLabels" :key="value" :label="label" :value="value" />
        </el-select>
      </el-form-item>
      <el-form-item label="关键词">
        <el-input v-model="filters.keyword" placeholder="考试名称" clearable @keyup.enter="search" />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </el-form-item>
    </el-form>

    <el-table v-loading="loading" :data="items" border>
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="name" label="考试名称" min-width="200" show-overflow-tooltip />
      <el-table-column prop="paper_id" label="试卷 ID" width="100" />
      <el-table-column label="开始时间" width="180">
        <template #default="{ row }">{{ formatTime(row.start_at) }}</template>
      </el-table-column>
      <el-table-column label="结束时间" width="180">
        <template #default="{ row }">{{ formatTime(row.end_at) }}</template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="statusTypes[row.status as ExamStatus]">
            {{ statusLabels[row.status as ExamStatus] }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="430" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openParticipants(row)">应考名单</el-button>
          <el-button v-if="row.status === 'CREATED'" link type="primary" @click="openEdit(row)">
            编辑
          </el-button>
          <el-button v-if="row.status === 'CREATED'" link type="success" @click="startExam(row)">
            开始
          </el-button>
          <el-button v-if="row.status === 'ONGOING'" link type="warning" @click="finishExam(row)">
            结束
          </el-button>
          <el-button v-if="row.status === 'FINISHED'" link type="warning" @click="startGrading(row)">
            开始阅卷
          </el-button>
          <el-button link type="primary" @click="router.push(`/exams/${row.id}/review`)">复核</el-button>
          <el-button
            v-if="row.status === 'GRADED'"
            link
            type="success"
            @click="router.push(`/exams/${row.id}/report`)"
          >
            报告
          </el-button>
          <el-button link @click="exportScores(row)">导出成绩</el-button>
          <el-button v-if="row.status === 'CREATED'" link type="danger" @click="deleteExam(row)">
            删除
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      class="pager"
      layout="total, sizes, prev, pager, next"
      :page-sizes="[10, 20, 50]"
      :total="total"
      @current-change="fetchExams"
      @size-change="search"
    />
  </el-card>

  <el-dialog
    v-model="createVisible"
    :title="editingExam ? '编辑考试' : '新建考试'"
    width="560px"
  >
    <el-form label-width="90px">
      <el-form-item label="选择试卷" required>
        <el-select
          v-model="form.paper_id"
          filterable
          placeholder="仅可选择已发布试卷"
          style="width: 100%"
          :disabled="Boolean(editingExam)"
          @change="onPaperChange"
        >
          <el-option
            v-for="paper in publishedPapers"
            :key="paper.id"
            :label="`${paper.name}（${paper.total_score} 分）`"
            :value="paper.id"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="考试名称" required>
        <el-input v-model="form.name" maxlength="128" placeholder="请输入考试名称" />
      </el-form-item>
      <el-form-item label="起止时间" required>
        <el-date-picker
          v-model="timeRange"
          type="datetimerange"
          range-separator="至"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          style="width: 100%"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="createVisible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="saveExam">
        {{ editingExam ? "保存修改" : "创建考试" }}
      </el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="participantVisible" :title="`应考名单 · ${currentExam?.name ?? ''}`" width="640px">
    <el-alert
      v-if="currentExam?.status !== 'CREATED'"
      title="考试已开始，名单只读。"
      type="info"
      :closable="false"
      class="notice"
    />
    <el-input
      v-model="studentIdsText"
      type="textarea"
      :rows="4"
      :disabled="currentExam?.status !== 'CREATED'"
      placeholder="输入学生 ID，多个 ID 用逗号或换行分隔"
    />
    <el-table :data="participants" border size="small" class="participant-table" max-height="280">
      <el-table-column prop="student_id" label="学生 ID" width="120" />
      <el-table-column prop="name" label="姓名" />
      <el-table-column prop="class_code" label="班级" width="140">
        <template #default="{ row }">{{ row.class_code || "-" }}</template>
      </el-table-column>
    </el-table>
    <template #footer>
      <el-button @click="participantVisible = false">关闭</el-button>
      <el-button
        v-if="currentExam?.status === 'CREATED'"
        type="primary"
        :loading="submitting"
        @click="saveParticipants"
      >
        保存名单
      </el-button>
    </template>
  </el-dialog>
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
.filters {
  margin-bottom: 8px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
.notice {
  margin-bottom: 12px;
}
.participant-table {
  margin-top: 16px;
}
</style>
