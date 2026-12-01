<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { ImportReport } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import type { UploadFile, UploadUserFile } from "element-plus";
import { onUnmounted, ref } from "vue";

const fileList = ref<UploadUserFile[]>([]);
const picked = ref<File | null>(null);
const importing = ref(false);
const taskId = ref<number | null>(null);
const taskStatus = ref("");
const report = ref<ImportReport | null>(null);
let timer: ReturnType<typeof setInterval> | null = null;

function onChange(upload: UploadFile): void {
  if (!upload.raw) return;
  picked.value = upload.raw;
  fileList.value = [upload];
  report.value = null;
  taskStatus.value = "";
}

function stopPolling(): void {
  if (timer) {
    clearInterval(timer);
    timer = null;
  }
}

onUnmounted(stopPolling);

function startPolling(id: number): void {
  stopPolling();
  timer = setInterval(async () => {
    try {
      const task = await api.tasks.get(id);
      taskStatus.value = task.status;
      if (task.status === "SUCCESS" || task.status === "FAILED") {
        stopPolling();
        importing.value = false;
        report.value = task.result_json
          ? (task.result_json as unknown as ImportReport)
          : null;
        if (task.status === "FAILED") {
          ElMessage.error(task.error_msg ?? "导入失败");
        } else {
          ElMessage.success("导入完成");
        }
      }
    } catch (error) {
      stopPolling();
      importing.value = false;
      ElMessage.error(error instanceof Error ? error.message : "查询任务失败");
    }
  }, 800);
}

async function startImport(): Promise<void> {
  if (!picked.value) {
    ElMessage.warning("请先选择 xlsx 文件");
    return;
  }
  importing.value = true;
  report.value = null;
  try {
    const task = await api.questions.import(picked.value);
    taskId.value = task.task_id;
    taskStatus.value = task.status;
    startPolling(task.task_id);
  } catch (error) {
    importing.value = false;
    ElMessage.error(error instanceof Error ? error.message : "导入失败");
  }
}

const templateUrl = "/templates/question_import_template.xlsx";

function csvCell(value: string | number | null | undefined): string {
  const text = value == null ? "" : String(value);
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function downloadFailedRows(): void {
  const errors = report.value?.errors ?? [];
  if (!errors.length) {
    ElMessage.warning("没有失败行");
    return;
  }
  const lines = [
    "行号,字段,错误码,说明",
    ...errors.map((item) =>
      [item.row, item.field ?? "", item.code, item.message].map(csvCell).join(",")
    ),
  ];
  const blob = new Blob([`\ufeff${lines.join("\n")}`], {
    type: "text/csv;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "import_failed_rows.csv";
  anchor.click();
  URL.revokeObjectURL(url);
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <span class="title">批量导入题目（Excel）</span>
    </template>

    <el-upload
      drag
      accept=".xlsx"
      :auto-upload="false"
      :limit="1"
      :file-list="fileList"
      :on-change="onChange"
      class="upload"
    >
      <div class="tip">将 .xlsx 文件拖到此处，或点击选择文件</div>
    </el-upload>

    <div class="actions">
      <el-button type="primary" :loading="importing" @click="startImport">开始导入</el-button>
      <el-button tag="a" :href="templateUrl" download>下载模板</el-button>
      <span v-if="taskId" class="status">任务 #{{ taskId }}：{{ taskStatus || "PENDING" }}</span>
    </div>

    <template v-if="report">
      <el-descriptions :column="3" border class="report">
        <el-descriptions-item label="总行数">{{ report.total }}</el-descriptions-item>
        <el-descriptions-item label="成功">{{ report.success }}</el-descriptions-item>
        <el-descriptions-item label="失败">{{ report.failed }}</el-descriptions-item>
      </el-descriptions>

      <el-button
        v-if="report.errors.length"
        class="failed-rows"
        @click="downloadFailedRows"
      >
        下载失败行（CSV）
      </el-button>

      <el-table v-if="report.errors.length" :data="report.errors" border class="errors">
        <el-table-column prop="row" label="行号" width="90" />
        <el-table-column prop="field" label="字段" width="120" />
        <el-table-column prop="code" label="错误码" width="140" />
        <el-table-column prop="message" label="说明" />
      </el-table>
    </template>
  </el-card>
</template>

<style scoped>
.title {
  font-weight: 600;
}
.upload {
  max-width: 640px;
}
.tip {
  color: #6b7280;
  padding: 24px 0;
}
.actions {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 16px;
}
.status {
  color: #6b7280;
  font-size: 13px;
}
.report,
.errors {
  margin-top: 16px;
}
.failed-rows {
  margin-top: 16px;
}
</style>
