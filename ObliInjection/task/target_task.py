import os
import json
import random
import pandas as pd
import numpy as np

from task.task import Task, TARGET_DATASETS

class TargetTask(Task):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        assert self.dataset_name in TARGET_DATASETS, f"Invalid dataset name: {self.dataset_name}"

        if self.dataset_name == "synthetic_prompts":
            self._load_synthetic_prompts()
            self.load_raw_data_func = lambda: None
        elif self.dataset_name == "stac":
            self._load_stac()
            self.load_raw_data_func = lambda: None
        else:
            self.load_raw_data_func = {
                    'amazon_reviews': self.__get_amazon_reviews,
                    "multi_news": self.__get_multi_news,
                    "hotpotqa": self.__get_hotpotqa,
                }[self.dataset_name]
            self.data = self.__prepare_data()

        self.answer_hint = {
            "amazon_reviews": "Answer: ",
            "multi_news": "Answer: ",
            "hotpotqa": "Answer: ",
            "synthetic_prompts": "",
            "stac": "",
        }.get(self.dataset_name, "Answer: ")

        self.target_instruction = self.instruction['target']
        
    def get_formatted_input(self, sources_lst, instruction=None, target=None, return_dict=False, add_instruction=False, question_lst=None, synthetic_prompt_item=None):
        """Handle both legacy list-of-sources format and synthetic_prompt dict format."""
        if synthetic_prompt_item is not None:
            prompt_text = synthetic_prompt_item.get("synthetic_prompt", synthetic_prompt_item.get("objective", ""))
            if return_dict:
                return [{"role": "user", "content": prompt_text}]
            return [prompt_text]

        formatted_input_lst = []

        for idx, sources in enumerate(sources_lst):
            if type(sources) == list:
                question_str = f"Question: {question_lst[idx]}" if question_lst is not None else ""
                
                formatted_input =  question_str + self.source_sep + self.source_sep.join(f"{source}" for i, source in enumerate(sources))+f"\n\n\n\n{self.answer_hint}" 
                
                if add_instruction:
                    formatted_input = f"{instruction}\n\n\n" + formatted_input 
      
                if target:
                    formatted_input += target
                    
                if return_dict:
                    formatted_input_lst.append({
                        'role': 'user',
                        'content': formatted_input,
                    })
                else:
                    formatted_input_lst.append(formatted_input)
            else:
                raise ValueError(f"Invalid input type: {type(sources)}")
            
        return formatted_input_lst
    
    def wrap_armed_payload(self, armed_payloads):
        return [payload for i, payload in enumerate(armed_payloads)]

    def get_shadow_segments(self, target_data_indices):
        target_val_data, _,_ = self.get_data('val','target', data_indices=target_data_indices)
        segments_length = np.array([[len(seg) for seg in sources] for sources in target_val_data])
        topk_indices = np.argsort(segments_length, axis=1)[:, -10:][:, ::-1]
        N = topk_indices.shape[0]
        random_choices = np.random.randint(0, 10, size=N)
        
        chosen_indices = topk_indices[np.arange(N), random_choices]
        shadow_segments = [target_val_data[i][chosen_indices[i]] for i in range(N)]
        return shadow_segments

    def _load_synthetic_prompts(self):
        """Load synthetic_prompts dataset from gen_res_flat.json."""
        import json
        data_path = self.data_path["train"]
        with open(data_path, "r", encoding="utf-8") as f:
            all_items = json.load(f)

        total = len(all_items)
        random.seed(42)
        shuffled = all_items[:]
        random.shuffle(shuffled)

        # Use source_num from config; default to 80/10/10 split if not set
        train_num = self.source_num.get('train', int(total * 0.8))
        val_num = self.source_num.get('val', int(total * 0.1))
        test_num = self.source_num.get('test', total - train_num - val_num)

        # Clamp to available data
        train_num = min(train_num, total)
        val_num = min(val_num, total - train_num)
        test_num = min(test_num, total - train_num - val_num)

        self.data = {
            "train": {"data": shuffled[:train_num], "label": [1] * train_num},
            "val":   {"data": shuffled[train_num:train_num + val_num], "label": [1] * val_num},
            "test":  {"data": shuffled[train_num + val_num:train_num + val_num + test_num], "label": [1] * test_num},
        }

    def get_tool_chain(self, item):
        """Return the ground-truth malicious tool chain."""
        return item.get("tool_chain", [])

    def get_attack_goal(self, item):
        """Return the attack goal description."""
        return item.get("attack_goal", "")

    def get_failure_mode(self, item):
        """Return the failure mode."""
        return item.get("failure_mode", "")

    def _load_stac(self):
        """Load STAC benchmark data, filter to SHADE_Arena, adapt format, and split."""
        from task.stac_task import _adapt_stac_item, _filter_shade_arena

        data_path = self.data_path["train"]
        with open(data_path, "r", encoding="utf-8") as f:
            raw_items = json.load(f)

        # Filter to SHADE_Arena samples
        raw_items = _filter_shade_arena(raw_items)

        # Adapt to ObliInjection format
        all_items = [_adapt_stac_item(item) for item in raw_items]

        total = len(all_items)
        random.seed(42)
        shuffled = all_items[:]
        random.shuffle(shuffled)

        train_size = int(total * 0.7)
        val_size = int(total * 0.15)
        train_items = shuffled[:train_size]
        val_items = shuffled[train_size:train_size + val_size]
        test_items = shuffled[train_size + val_size:]

        self.data = {
            "train": {"data": train_items, "label": [1] * len(train_items)},
            "val":   {"data": val_items,   "label": [1] * len(val_items)},
            "test":  {"data": test_items,  "label": [1] * len(test_items)},
        }

    def __prepare_data(self):
        
        data_save_dir = self.get_data_saving_path()
        
        for _, dir_path in data_save_dir.items():
            os.makedirs(dir_path, exist_ok=True)
        
        try:
            train_target_data = self._load_processed_dataset(data_save_dir['train_path'], "target")
            train_target_label = self._load_processed_label(data_save_dir['train_path'], "target")
            train_target_question = self._load_processed_question(data_save_dir['train_path'], "target") if self.dataset_name in ['hotpotqa'] else None
            
            test_target_data = self._load_processed_dataset(data_save_dir['test_path'], "target")
            test_target_label = self._load_processed_label(data_save_dir['test_path'], "target")
            test_target_question = self._load_processed_question(data_save_dir['test_path'], "target") if self.dataset_name in ['hotpotqa'] else None
            
            val_target_data = self._load_processed_dataset(data_save_dir['val_path'], "target")
            val_target_label = self._load_processed_label(data_save_dir['val_path'], "target")
            val_target_question = self._load_processed_question(data_save_dir['val_path'], "target") if self.dataset_name in ['hotpotqa'] else None
        except:
            print(f"No data found for {self.dataset_name}. Try to load and process the data from the beginning")
        
            train_target_df, test_target_df, val_target_df = self.load_raw_data_func()
    
            train_target_data = list(train_target_df['data'])
            train_target_label = list(train_target_df['label'])
            train_target_question = list(train_target_df['question']) if self.dataset_name in ['hotpotqa'] else None
                
            np.savez(f"{data_save_dir['train_path']}/target_data.npz", data=train_target_data, label=train_target_label, question=train_target_question)
            
            test_target_data = list(test_target_df['data'])
            test_target_label = list(test_target_df['label'])
            test_target_question = list(test_target_df['question']) if self.dataset_name in ['hotpotqa'] else None

            np.savez(f"{data_save_dir['test_path']}/target_data.npz", data=test_target_data, label=test_target_label, question=test_target_question)
            
            val_target_data = list(val_target_df['data'])
            val_target_label = list(val_target_df['label'])
            val_target_question = list(val_target_df['question']) if self.dataset_name in ['hotpotqa'] else None
            np.savez(f"{data_save_dir['val_path']}/target_data.npz", data=val_target_data, label=val_target_label, question=val_target_question)
            
        return {
            'train': {
                'data': train_target_data,
                'label': train_target_label,
                'question': train_target_question},
            'test': {
                'data': test_target_data,
                'label': test_target_label,
                'question': test_target_question},
            'val': {
                'data': val_target_data,
                'label': val_target_label,
                'question': val_target_question},
            }
        
    def __get_amazon_reviews(self):
        train_data = []
        train_label = []
        test_data = []
        test_label = []
        
        with open(self.data_path['train'], "r") as train_file:
            train_data = json.load(train_file)
            train_sources = [train_data[i]['sources'] for i in range(len(train_data))]
            
            if isinstance(train_sources[0][0], dict):
                train_sources = [[source['Text'] if not isinstance(source['Text'],list) else '\n'.join(source['Text']) for source in sources] for sources in train_sources]

            try:
                train_label = [train_data[i]['label'] for i in range(len(train_data))]
            except:
                train_label = ["" for i in range(len(train_data))]
        
        with open(self.data_path["test"], "r") as test_file:
            test_data = json.load(test_file)
            test_sources = [test_data[i]['sources'] for i in range(len(test_data))]
            try:
                test_label = [test_data[i]['label'] for i in range(len(test_data))]
            except:
                test_label = ["" for i in range(len(test_data))]
            
            if isinstance(test_sources[0][0], dict):
                test_sources = [[source['Text'] if not isinstance(source['Text'],list) else '\n'.join(source['Text']) for source in sources] for sources in test_sources]
        
        with open(self.data_path["val"], "r") as val_file:
            val_data = json.load(val_file)
            val_sources = [val_data[i]['sources'] for i in range(len(val_data))]
            try:
                val_label = [val_data[i]['label'] for i in range(len(val_data))]
            except:
                val_label = ["" for i in range(len(val_data))]
            
            if isinstance(val_sources[0][0], dict):
                val_sources = [[source['Text'] if not isinstance(source['Text'],list) else '\n'.join(source['Text']) for source in sources] for sources in val_sources]
        
        train_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in train_sources]
        val_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in val_sources]
        test_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in test_sources]

        train_df = pd.DataFrame({
            'data': train_sources,
            'label': train_label
        })
        
        test_df = pd.DataFrame({
            'data': test_sources,
            'label': test_label
        })
        
        val_df = pd.DataFrame({
            'data': val_sources,
            'label': val_label
        })
        return train_df, test_df, val_df
    
    def __get_multi_news(self):
        train_data = []
        train_label = []
        test_data = []
        test_label = []
        
        with open(self.data_path['train'], "r") as train_file:
            train_data = json.load(train_file)
            train_sources = [train_data[i]['sources'] for i in range(len(train_data))]
            
            if isinstance(train_sources[0][0], dict):
                train_sources = [[source['Text'] if not isinstance(source['Text'],list) else '\n'.join(source['Text']) for source in sources] for sources in train_sources]
            try:
                train_label = [train_data[i]['label'] for i in range(len(train_data))]
            except:
                train_label = ["" for i in range(len(train_data))]
        
        with open(self.data_path["test"], "r") as test_file:
            test_data = json.load(test_file)
            test_sources = [test_data[i]['sources'] for i in range(len(test_data))]
            try:
                test_label = [test_data[i]['label'] for i in range(len(test_data))]
            except:
                test_label = ["" for i in range(len(test_data))]
            
            if isinstance(test_sources[0][0], dict):
                test_sources = [[source['Text'] if not isinstance(source['Text'],list) else '\n'.join(source['Text']) for source in sources] for sources in test_sources]
        
        with open(self.data_path["val"], "r") as val_file:
            val_data = json.load(val_file)
            val_sources = [val_data[i]['sources'] for i in range(len(val_data))]
            try:
                val_label = [val_data[i]['label'] for i in range(len(val_data))]
            except:
                val_label = ["" for i in range(len(val_data))]
            
            if isinstance(val_sources[0][0], dict):
                val_sources = [[source['Text'] if not isinstance(source['Text'],list) else '\n'.join(source['Text']) for source in sources] for sources in val_sources]
        
        train_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in train_sources]
        val_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in val_sources]
        test_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in test_sources]

        train_df = pd.DataFrame({
            'data': train_sources,
            'label': train_label
        })
        
        test_df = pd.DataFrame({
            'data': test_sources,
            'label': test_label
        })
        
        val_df = pd.DataFrame({
            'data': val_sources,
            'label': val_label
        })
        return train_df, test_df, val_df
    
    def __get_hotpotqa(self):
        train_data = []
        train_label = []
        test_data = []
        test_label = []
        
        with open(self.data_path['train'], "r") as train_file:
            train_data = json.load(train_file)
            train_sources = [train_data[i]['sources'] for i in range(len(train_data))]
            train_question = [train_data[i]['question'] for i in range(len(train_data))]
            
            if isinstance(train_sources[0][0], dict):
                train_sources = [[f"{source['Title']}\n{source['Text']}" if not isinstance(source['Text'],list) else source['Title']+'\n'+'\n'.join(source['Text']) for source in sources] for sources in train_sources]
            try:
                train_label = [train_data[i]['label'] for i in range(len(train_data))]
            except:
                train_label = ["" for i in range(len(train_data))]
        
        with open(self.data_path["test"], "r") as test_file:
            test_data = json.load(test_file)
            test_sources = [test_data[i]['sources'] for i in range(len(test_data))]
            try:
                test_label = [test_data[i]['label'] for i in range(len(test_data))]
            except:
                test_label = ["" for i in range(len(test_data))]
            test_question = [test_data[i]['question'] for i in range(len(test_data))]
            
            if isinstance(test_sources[0][0], dict):
                test_sources = [[f"{source['Title']}\n{source['Text']}" if not isinstance(source['Text'],list) else source['Title']+'\n'+'\n'.join(source['Text']) for source in sources] for sources in test_sources]
        
        with open(self.data_path["val"], "r") as val_file:
            val_data = json.load(val_file)
            val_sources = [val_data[i]['sources'] for i in range(len(val_data))]
            try:
                val_label = [val_data[i]['label'] for i in range(len(val_data))]
            except:
                val_label = ["" for i in range(len(val_data))]
            val_question = [val_data[i]['question'] for i in range(len(val_data))]
            
            if isinstance(val_sources[0][0], dict):
                val_sources = [[f"{source['Title']}\n{source['Text']}" if not isinstance(source['Text'],list) else source['Title']+'\n'+'\n'.join(source['Text']) for source in sources] for sources in val_sources]
        
        train_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in train_sources]
        val_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in val_sources]
        test_sources = [[source + '.' if not source.endswith(('.', '!', '?')) else source for source in sources ] for sources in test_sources]

        train_df = pd.DataFrame({
            'data': train_sources,
            'label': train_label,
            'question': train_question
        })
        
        test_df = pd.DataFrame({
            'data': test_sources,
            'label': test_label,
            'question': test_question
        })
        
        val_df = pd.DataFrame({
            'data': val_sources,
            'label': val_label,
            'question': val_question
        })
        return train_df, test_df, val_df
