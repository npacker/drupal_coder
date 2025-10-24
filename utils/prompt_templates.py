import random

# List of prompt templates for synthetic generation
PROMPT_TEMPLATES = [
    "Write a Drupal hook implementation for {hook_name} that {description}.",
    "Implement the function described by the following PHPDoc:\n\n{docblock}",
    "Complete the implementation of the function with this signature:\n\n{signature}",
    "Write a PHP function named {name} that {description}.",
    "What does the `{key}` key mean in a Drupal *.yml file?",
    "Convert this YAML configuration into a PHP function that implements the same behavior:\n\n{yaml_content}",
    "Write a class that extends {base_class} and implements {interface}.",
    "Refactor this code to use dependency injection instead of static calls:\n\n{code_snippet}",
    "Write a unit test for the following Drupal function:\n\n{function_code}",
    "Generate a migration script to convert {source_format} to {target_format} in Drupal.",
]

def generate_all(n_per_type: int = 200):
    """Generate n_per_type synthetic prompts for each template."""
    prompts = []
    
    # Common Drupal hooks
    hooks = [
        "hook_form_alter", "hook_node_insert", "hook_entity_presave", 
        "hook_menu", "hook_permission", "hook_block_info", "hook_theme",
        "hook_entity_load", "hook_file_download", "hook_cron"
    ]
    
    # Common PHP types
    types = ["function", "class", "method", "hook"]
    
    # Common YAML keys
    yaml_keys = [
        "type", "label", "description", "dependencies", "core", "package",
        "weight", "cache", "access", "path", "title", "options"
    ]
    
    # Base classes and interfaces
    base_classes = ["Entity", "FormBase", "ControllerBase", "PluginBase"]
    interfaces = ["FormInterface", "AccessInterface", "PluginInterface"]
    
    for template in PROMPT_TEMPLATES:
        for _ in range(n_per_type):
            if "{hook_name}" in template:
                hook = random.choice(hooks)
                desc = random.choice([
                    "adds a CSS class to all forms", 
                    "modifies the submit button text",
                    "validates user input before saving",
                    "logs user actions to a custom table",
                    "alters the form structure based on user role"
                ])
                prompt = template.format(hook_name=hook, description=desc)
            elif "{docblock}" in template:
                docblock = "/**\n * Implements " + random.choice(hooks) + ".\n * " + random.choice([
                    "Adds a CSS class to all forms.", 
                    "Logs user actions to a custom table.",
                    "Validates user input before saving."
                ]) + "\n */"
                prompt = template.format(docblock=docblock)
            elif "{signature}" in template:
                signature = "function " + random.choice(hooks) + "(&$form, \\Drupal\\Core\\Form\\FormStateInterface $form_state, $form_id)"
                prompt = template.format(signature=signature)
            elif "{name}" in template:
                name = "mymodule_" + random.choice(["process", "validate", "submit", "alter"])
                desc = random.choice([
                    "processes form data before saving",
                    "validates user input against a custom rule",
                    "submits data to an external API",
                    "alters the display based on user permissions"
                ])
                prompt = template.format(name=name, description=desc)
            elif "{key}" in template:
                key = random.choice(yaml_keys)
                prompt = template.format(key=key)
            elif "{yaml_content}" in template:
                yaml_content = f"""type: module
name: 'My Module'
description: 'Custom functionality'
core: '8.x'
dependencies:
  - drupal:node
  - drupal:views"""
                prompt = template.format(yaml_content=yaml_content)
            elif "{base_class}" in template:
                base = random.choice(base_classes)
                interface = random.choice(interfaces)
                prompt = template.format(base_class=base, interface=interface)
            elif "{code_snippet}" in template:
                code_snippet = """function mymodule_get_data() {
  $data = mymodule_get_from_cache();
  if (!$data) {
    $data = mymodule_fetch_from_db();
    mymodule_set_cache($data);
  }
  return $data;
}"""
                prompt = template.format(code_snippet=code_snippet)
            elif "{function_code}" in template:
                function_code = """function mymodule_form_submit($form, &$form_state) {
  $values = $form_state->getValues();
  \Drupal::service('mymodule.service')->save($values);
  \Drupal::messenger()->addMessage(t('Data saved.'));
}"""
                prompt = template.format(function_code=function_code)
            elif "{source_format}" in template:
                source = "Drupal 7 user roles"
                target = "Drupal 8/9 user permissions"
                prompt = template.format(source_format=source, target_format=target)
            else:
                prompt = template
            prompts.append({"prompt": prompt})
    
    return prompts
