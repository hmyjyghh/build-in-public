<?xml version="1.0" encoding="UTF-8"?>
<map version="1.0.1">
  <node TEXT="项目开发规范文档">
    <node TEXT="一、代码基础规范">
      <node TEXT="1.1 命名规则">
        <richcontent TYPE="NOTE"><html><head></head><body><p>变量、函数采用小驼峰命名；常量使用全大写下划线分隔；类名使用大驼峰。禁止使用无意义的单字母命名。</p></body></html></richcontent>
      </node>
      <node TEXT="1.2 注释要求">
        <richcontent TYPE="NOTE"><html><head></head><body><p>核心业务逻辑、复杂算法必须添加注释，说明目的与入参含义，不要重复描述显而易见的代码行为。</p></body></html></richcontent>
      </node>
    </node>
    <node TEXT="二、版本管理规范">
      <node TEXT="2.1 提交信息格式">
        <richcontent TYPE="NOTE"><html><head></head><body><p>提交消息统一遵循 类型: 简短描述，类型包含 feat、fix、docs、refactor、test、chore。</p></body></html></richcontent>
      </node>
      <node TEXT="2.2 分支策略">
        <richcontent TYPE="NOTE"><html><head></head><body><p>主分支为 main，开发新建 feature 分支，bug 修复使用 fix 分支，上线前合并并经过评审。</p></body></html></richcontent>
      </node>
    </node>
    <node TEXT="三、测试与发布">
      <node TEXT="3.1 单元测试">
        <richcontent TYPE="NOTE"><html><head></head><body><p>核心工具类、工具函数需要补充单元测试，保证覆盖率达标，修改代码同步更新用例。</p></body></html></richcontent>
      </node>
      <node TEXT="3.2 上线流程">
        <richcontent TYPE="NOTE"><html><head></head><body><p>自测 → 提 MR → 评审通过 → 合并 → 预发验证 → 正式发布，每一步留存记录。</p></body></html></richcontent>
      </node>
    </node>
  </node>
</map>