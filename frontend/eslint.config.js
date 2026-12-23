// 冻结区。前端代码规则：业务页面（features/）只能通过 platform/ 提供的东西访问后端和公共能力。
import pluginVue from 'eslint-plugin-vue'
import { defineConfigWithVueTs, vueTsConfigs } from '@vue/eslint-config-typescript'

export default defineConfigWithVueTs(
  {
    name: 'app/files-to-lint',
    files: ['**/*.{ts,mts,tsx,vue}'],
  },
  {
    name: 'app/files-to-ignore',
    ignores: ['**/dist/**', '**/coverage/**', 'src/api/schema.d.ts'],
  },
  pluginVue.configs['flat/recommended'],
  vueTsConfigs.recommended,
  {
    name: 'app/rules',
    rules: {
      'no-console': ['error', { allow: ['warn', 'error'] }],
      'no-debugger': 'error',
      '@typescript-eslint/no-explicit-any': 'error',
      'vue/multi-word-component-names': 'off',
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off',
      'vue/html-self-closing': 'off',
      'vue/block-lang': ['error', { script: { lang: 'ts' } }],
      'vue/component-api-style': ['error', ['script-setup']],
      'vue/no-v-html': 'error',
    },
  },
  {
    name: 'app/features-boundary',
    files: ['src/features/**/*.{ts,vue}'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['@/features/*/**', '../../*'],
              message: '业务页面之间不能互相引用。公共的东西请架构组放进 src/platform/。',
            },
          ],
          paths: [
            { name: 'axios', message: '请用 @/platform/api 里的 api 客户端，不要自己发请求。' },
            { name: 'openapi-fetch', message: '请用 @/platform/api 里的 api 客户端。' },
          ],
        },
      ],
      'no-restricted-globals': ['error', { name: 'fetch', message: '请用 @/platform/api 里的 api 客户端。' }],
    },
  },
)
