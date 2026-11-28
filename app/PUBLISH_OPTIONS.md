# 发作品可选项对照表

来源：真机发布抓包（note_id=6b0a8198000000002b004e07）+ 二进制字段表（137 个）

## 已实现可用

| 选项 | 字段路径 | 取值 | 状态 |
|---|---|---|---|
| 标题 | `common.title` | 字符串，≤20 字 | ✅ |
| 正文 | `common.desc` | 字符串，可含换行 | ✅ |
| 多图 | `image_info.images[]` | 数组，每项一个 file_id | ✅ 实测 3 图 |
| 公开可见 | `common.privacy_info.type` | `0`=公开 | ✅ |
| 水印 | `business_binds.SAVE_WATERMARK.switch` | `1`=开 `0`=关 | ✅ |
| 类型 | `common.type` | `normal`（图文） | ✅ |
| 位置开关 | `common.post_loc.poi_id` | `"no"`=不加位置 | ✅ |

## 待抓包确认

| 选项 | 可能字段 | 说明 |
|---|---|---|
| **话题标签** | `hash_tags` / `topics` / `hash_tag_list` | 4 种格式都试过，服务端静默忽略；需要真机抓一次 |
| **@ 用户** | `at_users` | 二进制有此字段 |
| **背景音乐** | `music` / `sound_track` / `bgm` / `music_id` | 二进制有 |
| **地点 POI** | `common.post_loc.poi_id` | 需要真实 poi_id，`"no"` 表示不加 |
| **可见范围** | `privacy_info.type` | `0`=公开；其它值（好友/仅自己）待确认 |
| **定时发布** | `post_timing` / `start_time` / `end_time` | 二进制有 |
| **允许下载** | `need_download_res` / `allow_download` | 二进制有 |
| **允许编辑** | `editable` | 二进制有 |
| **关注后评论** | `note_follow_comment` | 二进制有 |
| **添加组件** | `business_binds` / `component_state` / `component_tips` | 商品/活动/投票等 |
| **互动投票** | `interaction_vote` | 二进制有 |
| **活动模板** | `activity_template` | 二进制有 |
| **AI 主题** | `ai_theme` / `ai_async_info` | 二进制有 |
| **合拍/共创** | `image_co_produce` / `enable_co_produce` | 二进制有 |
| **商品** | `goods` / `goods_info` | 二进制有 |
| **表情贴纸** | `stickers_custom` / `stickers_neptune` / `sticks_emoji` | 贴纸到图片上 |
| **画布文字** | `canvas.texts[]` | 图片上的文字 |
| **长文转图** | `long_text_to_image` | 长文生成图片 |
| **全屏图** | `full_screen_img` | 二进制有 |

## 笔记详情返回的字段（可用于校验）

```
privacy        : {"type": 0}           可见范围
component_state: 0                     组件状态
post_timing    : false                 是否定时
visible_time   : 0                     可见时长
hash_tag       : []                    话题（成功时非空）
label_map      : 一堆状态标记
  save_watermark  "1"/"0"
  privacy_type    "0"
  note_edit_count "0"
  sourceType      "home"
```
