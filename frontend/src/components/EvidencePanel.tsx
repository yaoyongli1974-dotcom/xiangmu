import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  App,
  Button,
  Empty,
  Form,
  Input,
  List,
  Modal,
  Select,
  Space,
  Tag,
  Typography,
  Upload,
} from 'antd'
import type { UploadFile } from 'antd'
import { DeleteOutlined, DownloadOutlined, PaperClipOutlined, UploadOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'
import { createAttachment, deleteAttachment, listAttachments } from '../api/attachments'
import { documentErrorMessage, downloadDocument, uploadDocument } from '../api/documents'
import type { EvidenceAttachment, UUID } from '../api/types'
import { evidenceKindLabel, formatDateTime } from '../utils/format'

const DEFAULT_KINDS = [
  { value: 'site_photo', label: '现场照片' },
  { value: 'before_photo', label: '整改前照片' },
  { value: 'after_photo', label: '整改后照片' },
  { value: 'reinspection_photo', label: '复检照片' },
  { value: 'acceptance_doc', label: '验收附件' },
  { value: 'other', label: '其他证据' },
]

interface EvidencePanelProps {
  projectId: UUID
  entityType: string
  entityId: UUID
  canManage: boolean
  kinds?: Array<{ value: string; label: string }>
  compact?: boolean
}

interface UploadValues {
  evidence_kind: string
  note?: string
}

export function EvidencePanel({
  projectId,
  entityType,
  entityId,
  canManage,
  kinds = DEFAULT_KINDS,
  compact = false,
}: EvidencePanelProps) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [fileList, setFileList] = useState<UploadFile[]>([])
  const [form] = Form.useForm<UploadValues>()

  const attachmentsQuery = useQuery({
    queryKey: ['attachments', projectId, entityType, entityId],
    queryFn: () => listAttachments(projectId, { entity_type: entityType, entity_id: entityId }),
  })

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['attachments', projectId, entityType, entityId] })
  }

  const uploadMutation = useMutation({
    mutationFn: async (values: UploadValues) => {
      const file = fileList[0]?.originFileObj
      if (!file) {
        throw new Error('请选择需要上传的凭证文件')
      }
      const uploaded = await uploadDocument(file, projectId)
      return createAttachment(projectId, {
        entity_type: entityType,
        entity_id: entityId,
        file_id: uploaded.id,
        evidence_kind: values.evidence_kind,
        note: values.note?.trim() || null,
      })
    },
    onSuccess: () => {
      message.success('证据已关联')
      setOpen(false)
      setFileList([])
      form.resetFields()
      invalidate()
    },
    onError: (error) => message.error(documentErrorMessage(error, '证据上传失败')),
  })

  const removeMutation = useMutation({
    mutationFn: (attachment: EvidenceAttachment) => deleteAttachment(attachment.id),
    onSuccess: () => {
      message.success('证据关联已移除')
      invalidate()
    },
    onError: (error) => message.error(errorMessage(error, '移除证据失败')),
  })

  const download = async (attachment: EvidenceAttachment) => {
    try {
      const blob = await downloadDocument(attachment.file_id)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = attachment.file_name
      anchor.click()
      URL.revokeObjectURL(url)
    } catch (error) {
      message.error(documentErrorMessage(error, '下载证据失败'))
    }
  }

  const items = attachmentsQuery.data ?? []

  return (
    <div>
      <Space style={{ marginBottom: 8 }}>
        <Typography.Text strong>施工证据</Typography.Text>
        {canManage ? (
          <Button size="small" icon={<UploadOutlined />} onClick={() => setOpen(true)}>
            上传证据
          </Button>
        ) : null}
      </Space>
      {attachmentsQuery.isError ? (
        <Typography.Text type="danger">证据加载失败：{errorMessage(attachmentsQuery.error)}</Typography.Text>
      ) : null}
      {items.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无施工证据" />
      ) : (
        <List
          size={compact ? 'small' : 'default'}
          dataSource={items}
          renderItem={(item) => (
            <List.Item
              actions={[
                <Button
                  key="download"
                  size="small"
                  type="link"
                  icon={<DownloadOutlined />}
                  disabled={item.file_accessible === false}
                  onClick={() => void download(item)}
                >
                  下载
                </Button>,
                ...(canManage
                  ? [
                      <Button
                        key="delete"
                        size="small"
                        type="link"
                        danger
                        icon={<DeleteOutlined />}
                        loading={removeMutation.isPending}
                        onClick={() => removeMutation.mutate(item)}
                      >
                        移除
                      </Button>,
                    ]
                  : []),
              ]}
            >
              <List.Item.Meta
                avatar={<PaperClipOutlined />}
                title={
                  <Space wrap>
                    <span>{item.file_name}</span>
                    <Tag color="blue">{evidenceKindLabel(item.evidence_kind)}</Tag>
                    {item.file_accessible === false ? (
                      <Tag color="red">文件异常（{item.file_status ?? 'deleted'}）</Tag>
                    ) : null}
                    <Typography.Text type="secondary">
                      {(item.size_bytes / 1024).toFixed(1)} KB
                    </Typography.Text>
                  </Space>
                }
                description={
                  <Space direction="vertical" size={0}>
                    {item.note ? <Typography.Text>{item.note}</Typography.Text> : null}
                    <Typography.Text type="secondary">
                      {formatDateTime(item.created_at)}
                    </Typography.Text>
                  </Space>
                }
              />
            </List.Item>
          )}
        />
      )}
      <Modal
        title="上传施工证据"
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={uploadMutation.isPending}
        okText="上传并关联"
      >
        <Form
          form={form}
          layout="vertical"
          initialValues={{ evidence_kind: kinds[0]?.value ?? 'other' }}
          onFinish={(values) => uploadMutation.mutate(values)}
        >
          <Form.Item label="凭证文件" required>
            <Upload
              maxCount={1}
              fileList={fileList}
              beforeUpload={() => false}
              onChange={({ fileList: next }) => setFileList(next)}
            >
              <Button icon={<UploadOutlined />}>选择文件</Button>
            </Upload>
          </Form.Item>
          <Form.Item name="evidence_kind" label="证据类型" rules={[{ required: true }]}>
            <Select options={kinds} />
          </Form.Item>
          <Form.Item name="note" label="说明">
            <Input.TextArea rows={2} maxLength={500} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
